"""PostgreSQL services. All values are bound parameters; identifiers are quoted."""
from __future__ import annotations

import base64
import csv
import datetime as dt
import decimal
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

import psycopg
from psycopg import sql
import sqlglot
from sqlglot import exp
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

ROOT = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True)
BACKUPS = DATA / 'backups'
BACKUPS.mkdir(exist_ok=True)
TYPES = ['text', 'varchar(255)', 'bigint', 'integer', 'numeric(15,2)', 'date', 'timestamp', 'boolean']
OPERATORS = ['содержит', 'начинается с', '=', '≠', '>', '≥', '<', '≤', 'между', 'пусто (NULL)', 'не NULL']


def write_json(path, value):
    path = Path(path)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=encode), encoding='utf-8')
    tmp.replace(path)


def encode(v):
    if isinstance(v, decimal.Decimal): return {'__type__': 'decimal', 'value': str(v)}
    if isinstance(v, (dt.datetime, dt.date, dt.time)): return {'__type__': type(v).__name__, 'value': v.isoformat()}
    if isinstance(v, (bytes, memoryview)): return {'__type__': 'bytes', 'value': base64.b64encode(v).decode()}
    if isinstance(v, uuid.UUID): return {'__type__': 'uuid', 'value': str(v)}
    raise TypeError(f'Unsupported value: {type(v).__name__}')


def decode(v):
    kind = v.get('__type__')
    converters = {'decimal': decimal.Decimal, 'datetime': dt.datetime.fromisoformat,
                  'date': dt.date.fromisoformat, 'time': dt.time.fromisoformat,
                  'bytes': base64.b64decode, 'uuid': uuid.UUID}
    return converters[kind](v['value']) if kind in converters and set(v) == {'__type__', 'value'} else v


def load_json(path, fallback=None):
    if not Path(path).exists(): return fallback
    return json.loads(Path(path).read_text(encoding='utf-8'), object_hook=decode)


def valid_name(value):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]{0,62}', value):
        raise ValueError('Имя: латинские буквы, цифры и _, до 63 символов; первый символ не цифра.')
    return value


def read_query(text):
    """Deny side-effecting SELECT functions as well as DDL/DML, including inside CTEs."""
    trees = sqlglot.parse(text, read='postgres')
    if len(trees) != 1 or not isinstance(trees[0], exp.Query):
        raise ValueError('Допускается один запрос SELECT или WITH … SELECT.')
    tree = trees[0]
    blocked = ('Insert','Update','Delete','Create','Drop','Alter','Command','Copy','Into','Lock',
               'Transaction','Commit','Rollback','Grant','Revoke','Merge','Execute','Use')
    allowed_funcs = {'COUNT','SUM','AVG','MIN','MAX','ROUND','ABS','CEIL','CEILING','FLOOR','TRUNC',
        'COALESCE','NULLIF','UPPER','LOWER','LENGTH','CHAR_LENGTH','CHARACTER_LENGTH','CONCAT',
        'CONCAT_WS','SUBSTRING','TRIM','LTRIM','RTRIM','REPLACE','CAST','TRY_CAST','EXTRACT',
        'DATE_TRUNC','DATE_PART','TO_CHAR','TO_DATE','CURRENT_DATE','CURRENT_TIMESTAMP','NOW',
        'ROW_NUMBER','RANK','DENSE_RANK','LAG','LEAD','FIRST_VALUE','LAST_VALUE','GREATEST','LEAST',
        'CASE','IF','AND','OR','ARRAY_AGG','STRING_AGG','GROUP_CONCAT','AGE','EXISTS','TIME_TO_STR','TRANSLATE'}
    for node in tree.walk():
        if type(node).__name__ in blocked:
            raise ValueError('Изменение данных и блокировки в запросах запрещены.')
        if isinstance(node, exp.Table) and (node.catalog or node.db not in ('', 'public')):
            raise ValueError('Запросы работают только с таблицами схемы public.')
        if isinstance(node, exp.Table) and node.name.lower().startswith(('pg_','sql_')):
            raise ValueError('Системные таблицы недоступны для аналитических запросов.')
        if isinstance(node, exp.Dot) and isinstance(node.expression, exp.Func):
            raise ValueError('Вызов функций с указанием схемы не разрешён.')
        if isinstance(node, exp.Func):
            name = node.name.upper() if isinstance(node, exp.Anonymous) else node.sql_name().upper()
            if name not in allowed_funcs: raise ValueError(f'Функция {name} не разрешена для аналитических запросов.')
    return text.strip().rstrip(';')


class Database:
    def __init__(self, config): self.config = dict(config)

    def connect(self, dbname=None, autocommit=False):
        fields = {k:self.config[k] for k in ('host','port','user','password','dbname') if k in self.config}
        if dbname: fields['dbname'] = dbname
        return psycopg.connect(**fields, connect_timeout=7, autocommit=autocommit,
                               application_name='BankDesk', options='-c search_path=pg_catalog,public')

    def tables(self):
        with self.connect() as c:
            return [r[0] for r in c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name")]

    def columns(self, table):
        with self.connect() as c:
            cur = c.execute("""SELECT column_name,data_type,is_nullable,column_default,is_identity,is_generated
                FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position""", (table,))
            return [dict(zip(['name','type','nullable','default','identity','generated'], r)) for r in cur]

    def primary_keys(self, table):
        with self.connect() as c:
            return [r[0] for r in c.execute("""SELECT a.attname FROM pg_index i
                JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=ANY(i.indkey)
                WHERE i.indrelid=to_regclass(%s) AND i.indisprimary ORDER BY a.attnum""", ('public.'+sql.Identifier(table).as_string(c),))]

    def schema_text(self):
        with self.connect() as c:
            rows = c.execute("""SELECT table_name,column_name,data_type FROM information_schema.columns
                WHERE table_schema='public' ORDER BY table_name,ordinal_position""").fetchall()
            fks = c.execute("""SELECT conrelid::regclass::text,pg_get_constraintdef(oid)
                FROM pg_constraint WHERE contype='f' AND connamespace='public'::regnamespace""").fetchall()
        grouped={}
        for t,n,ty in rows:grouped.setdefault(t,[]).append(f'{n} {ty}')
        return '\n'.join('CREATE TABLE public.'+t+' ('+', '.join(columns)+');' for t,columns in grouped.items())+'\n'+'\n'.join(f'{t}: {d}' for t,d in fks)

    def relationships(self):
        with self.connect() as c:
            rows=c.execute("""SELECT con.conname, src.relname, dst.relname,
                array_agg(sa.attname ORDER BY k.n), array_agg(da.attname ORDER BY k.n)
                FROM pg_constraint con
                JOIN pg_class src ON src.oid=con.conrelid
                JOIN pg_namespace sn ON sn.oid=src.relnamespace
                JOIN pg_class dst ON dst.oid=con.confrelid
                JOIN pg_namespace dn ON dn.oid=dst.relnamespace
                CROSS JOIN LATERAL generate_subscripts(con.conkey,1) k(n)
                JOIN pg_attribute sa ON sa.attrelid=src.oid AND sa.attnum=con.conkey[k.n]
                JOIN pg_attribute da ON da.attrelid=dst.oid AND da.attnum=con.confkey[k.n]
                WHERE con.contype='f' AND sn.nspname='public' AND dn.nspname='public'
                GROUP BY con.conname,src.relname,dst.relname ORDER BY src.relname,con.conname""").fetchall()
        return [dict(zip(['name','source','target','source_columns','target_columns'],r)) for r in rows]

    def builder_schema(self):
        return {name:self.columns(name) for name in self.tables()}, self.relationships()

    def build_query(self,spec):
        """Compile a saved visual query; all names and values are quoted by psycopg."""
        schema,relations=self.builder_schema();base=spec['base']
        if base not in schema:raise ValueError('Основная таблица больше не существует.')
        active=[base];joins=[]
        for request in spec.get('joins',[]):
            relation=next((r for r in relations if r['name']==request['name'] and r['source']==request['source']),None)
            if not relation:raise ValueError('Связь таблиц больше не существует. Обнови конструктор.')
            src,dst=relation['source'],relation['target']
            if (src in active)==(dst in active):raise ValueError('Соединение должно добавлять одну новую связанную таблицу.')
            new=dst if src in active else src;active.append(new)
            kind=request['type']
            if kind not in ('INNER','LEFT','RIGHT','FULL'):raise ValueError('Неизвестный тип соединения.')
            on=sql.SQL(' AND ').join(sql.SQL('{} = {}').format(sql.Identifier(src,a),sql.Identifier(dst,b)) for a,b in zip(relation['source_columns'],relation['target_columns']))
            joins.append(sql.SQL(' {} JOIN {} ON {}').format(sql.SQL(kind),sql.Identifier('public',new),on))
        fieldmap={t+'.'+c['name']:(t,c['name']) for t in active for c in schema[t]}
        def field(key):
            if key not in fieldmap:raise ValueError('Поле отсутствует в выбранных таблицах: '+key)
            return sql.Identifier(*fieldmap[key])
        selected=spec.get('fields',[]);outputs=[];aliases=[];group=[];agg_expr={}
        for key in selected:
            item=field(key);alias=fieldmap[key][0]+'__'+fieldmap[key][1]
            outputs.append(sql.SQL('{} AS {}').format(item,sql.Identifier(alias)));aliases.append(alias);group.append(item)
        for a in spec.get('aggregates',[]):
            fn=a['function'];alias=valid_name(a['alias'])
            if fn not in ('COUNT','SUM','AVG','MIN','MAX'):raise ValueError('Неизвестный расчёт.')
            if alias in aliases:raise ValueError('Названия результатов должны отличаться.')
            if a['field']=='*':
                if fn!='COUNT':raise ValueError('Все строки (*) доступны только для COUNT.')
                item=sql.SQL('*')
            else:item=field(a['field'])
            expression=sql.SQL('{}({})').format(sql.SQL(fn),item)
            if fn=='AVG':expression=sql.SQL('ROUND({}::numeric, 2)').format(expression)
            outputs.append(sql.SQL('{} AS {}').format(expression,sql.Identifier(alias)));aliases.append(alias);agg_expr[alias]=expression
        if not outputs:raise ValueError('Отметь хотя бы одно поле результата или добавь расчёт.')
        def condition(expression,op,value,second):
            if op not in OPERATORS:raise ValueError('Неизвестное условие.')
            if op in ('пусто (NULL)','не NULL'):
                return sql.SQL('{} IS {}NULL').format(expression,sql.SQL('NOT ' if op=='не NULL' else ''))
            if op in ('содержит','начинается с'):
                pattern=value.replace('!','!!').replace('%','!%').replace('_','!_').lower()
                pattern=('%' if op=='содержит' else '')+pattern+'%'
                return sql.SQL("lower(translate({}::text, 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ', 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя')) LIKE {} ESCAPE '!'").format(expression,sql.Literal(pattern))
            if op=='между':return sql.SQL('{} BETWEEN {} AND {}').format(expression,sql.Literal(value),sql.Literal(second))
            return sql.SQL('{} {} {}').format(expression,sql.SQL({'=':'=','≠':'<>','>':'>','≥':'>=','<':'<','≤':'<='}[op]),sql.Literal(value))
        q=sql.SQL('SELECT {}{} FROM {}').format(sql.SQL('DISTINCT ' if spec.get('distinct') else ''),sql.SQL(', ').join(outputs),sql.Identifier('public',base))
        for j in joins:q+=j
        conditions=[condition(field(f[0]),*f[1:]) for f in spec.get('filters',[])]
        if conditions:q+=sql.SQL(' WHERE ')+sql.SQL(' OR ' if spec.get('logic')=='OR' else ' AND ').join(conditions)
        if agg_expr and group:q+=sql.SQL(' GROUP BY ')+sql.SQL(', ').join(group)
        having=[]
        for f in spec.get('having',[]):
            if f[0] not in agg_expr:raise ValueError('Для HAVING сначала добавь соответствующий расчёт.')
            having.append(condition(agg_expr[f[0]],*f[1:]))
        if having:q+=sql.SQL(' HAVING ')+sql.SQL(' AND ').join(having)
        sort=spec.get('sort','')
        if sort:
            if sort not in aliases:raise ValueError('Выбери сортировку по одному из полей результата.')
            q+=sql.SQL(' ORDER BY {} {}').format(sql.Identifier(sort),sql.SQL('DESC' if spec.get('descending') else 'ASC'))
        limit=int(spec.get('limit',0))
        if limit<0 or limit>1000000:raise ValueError('Лимит должен быть от 0 до 1 000 000.')
        if limit:q+=sql.SQL(' LIMIT {}').format(sql.Literal(limit))
        return self.sql_text(q)

    def filter_sql(self, table, filters=(), join='AND', order=None, descending=False):
        cols = {x['name']: x for x in self.columns(table)}
        clauses, params = [], []
        for field, op, value, second in filters:
            if field not in cols or op not in OPERATORS: raise ValueError('Неизвестный столбец или условие.')
            ident = sql.Identifier(field)
            if op in ('пусто (NULL)', 'не NULL'):
                clauses.append(sql.SQL('{} IS {}NULL').format(ident, sql.SQL('NOT ' if op=='не NULL' else '')))
            elif op in ('содержит','начинается с'):
                escaped = value.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
                # Cyrillic case folding also works in clusters initialised with C locale.
                clauses.append(sql.SQL("lower(translate({}::text, 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ', 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя')) LIKE %s ESCAPE E'\\\\'").format(ident))
                params.append(('%' if op=='содержит' else '')+escaped.lower()+'%')
            elif op=='между':
                clauses.append(sql.SQL('{} BETWEEN %s AND %s').format(ident)); params += [value,second]
            else:
                operator = {'=':'=', '≠':'<>','>':'>','≥':'>=','<':'<','≤':'<='}[op]
                clauses.append(sql.SQL('{} {} %s').format(ident,sql.SQL(operator)));params.append(value)
        q = sql.SQL('SELECT * FROM {}').format(sql.Identifier('public',table))
        if clauses: q += sql.SQL(' WHERE ')+sql.SQL(' OR ' if join=='OR' else ' AND ').join(clauses)
        keys = [order] if order in cols else self.primary_keys(table)
        if keys: q += sql.SQL(' ORDER BY ')+sql.SQL(', ').join(map(sql.Identifier,keys))+sql.SQL(' DESC' if descending else ' ASC')
        return q, params

    def select(self, query, params=(), limit=1000, offset=0, validate=False):
        if validate: query = read_query(query)
        with self.connect() as c:
            c.execute('SET TRANSACTION READ ONLY')
            c.execute("SET LOCAL statement_timeout='15s'")
            c.execute("SET LOCAL lock_timeout='3s'")
            q = sql.SQL(query) if isinstance(query,str) else query
            cur=c.execute(sql.SQL('SELECT * FROM ({}) AS bankdesk_result LIMIT {} OFFSET {}').format(q,sql.Literal(limit+1),sql.Literal(offset)), params or None)
            rows=cur.fetchall(); names=[d.name for d in cur.description]
            return names, rows[:limit], len(rows)>limit

    def sql_text(self, query):
        with self.connect() as c:return query.as_string(c) if hasattr(query,'as_string') else query

    def write_record(self, table, values, original=None, delete=False):
        keys=self.primary_keys(table)
        if original is not None and not keys: raise ValueError('Редактирование и удаление требуют первичного ключа.')
        names={x['name'] for x in self.columns(table)}
        if not set(values).issubset(names): raise ValueError('Структура таблицы изменилась. Обновите её.')
        with self.connect() as c:
            c.execute("SET LOCAL lock_timeout='5s'")
            if original is not None:
                where=sql.SQL(' AND ').join(sql.SQL('{} IS NOT DISTINCT FROM %s').format(sql.Identifier(k)) for k in keys)
                row=c.execute(sql.SQL('SELECT * FROM {} WHERE {} FOR UPDATE').format(sql.Identifier('public',table),where),[original[k] for k in keys]).fetchone()
                if row is None:raise ValueError('Запись уже удалена.')
                current=dict(zip([x['name'] for x in self.columns(table)],row))
                if current!=original:raise ValueError('Запись изменена другим пользователем. Обновите таблицу.')
                snap=BACKUPS/f'rows_{table}_{uuid.uuid4().hex[:12]}.json'
                write_json(snap,{'kind':'rows','version':1,'database':self.config['dbname'],'table':table,'rows':[current]})
                if delete:
                    c.execute(sql.SQL('DELETE FROM {} WHERE {}').format(sql.Identifier('public',table),where),[original[k] for k in keys])
                else:
                    if not values:return
                    assignments=sql.SQL(', ').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in values)
                    c.execute(sql.SQL('UPDATE {} SET {} WHERE {}').format(sql.Identifier('public',table),assignments,where),[*values.values(),*[original[k] for k in keys]])
            elif values:
                c.execute(sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(sql.Identifier('public',table),sql.SQL(', ').join(map(sql.Identifier,values)),sql.SQL(', ').join(sql.Placeholder() for _ in values)),list(values.values()))
            else:c.execute(sql.SQL('INSERT INTO {} DEFAULT VALUES').format(sql.Identifier('public',table)))

    def create_table(self, table, fields):
        valid_name(table)
        if not fields:raise ValueError('Добавьте хотя бы одно поле.')
        definitions=[];seen=set()
        for name, kind, nullable in fields:
            valid_name(name)
            if name=='id' or name in seen: raise ValueError('Имена полей должны быть уникальны; id создаётся автоматически.')
            if kind not in TYPES:raise ValueError('Неизвестный тип.')
            seen.add(name)
            definitions.append(sql.SQL('{} {} {}').format(sql.Identifier(name),sql.SQL(kind),sql.SQL('' if nullable else 'NOT NULL')))
        with self.connect() as c:
            c.execute(sql.SQL('CREATE TABLE {} (id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, {})').format(sql.Identifier('public',table),sql.SQL(', ').join(definitions)))

    def change_column(self, table, action, name, kind=None, new_name=None):
        if action=='add': valid_name(name)
        if kind is not None and kind not in TYPES:raise ValueError('Неизвестный тип.')
        with self.connect() as c:
            c.execute("SET LOCAL lock_timeout='5s'")
            head=sql.SQL('ALTER TABLE {} ').format(sql.Identifier('public',table))
            if action=='add':q=head+sql.SQL('ADD COLUMN {} {}').format(sql.Identifier(name),sql.SQL(kind))
            elif action=='drop':q=head+sql.SQL('DROP COLUMN {} RESTRICT').format(sql.Identifier(name))
            elif action=='rename':
                valid_name(new_name);q=head+sql.SQL('RENAME COLUMN {} TO {}').format(sql.Identifier(name),sql.Identifier(new_name))
            elif action=='type':q=head+sql.SQL('ALTER COLUMN {} TYPE {} USING {}::{}').format(sql.Identifier(name),sql.SQL(kind),sql.Identifier(name),sql.SQL(kind))
            else:raise ValueError('Неизвестная операция.')
            c.execute(q)

    def drop_table(self, table):
        with self.connect() as c:
            c.execute("SET LOCAL lock_timeout='5s'")
            c.execute(sql.SQL('DROP TABLE {} RESTRICT').format(sql.Identifier('public',table)))

    def snapshot_rows(self, table, path):
        with self.connect() as c:
            cur=c.execute(sql.SQL('SELECT * FROM {}').format(sql.Identifier('public',table)))
            names=[d.name for d in cur.description]
            rows=[dict(zip(names,row)) for row in cur]
        write_json(path,{'kind':'rows','version':1,'database':self.config['dbname'],'table':table,'rows':rows})
        return len(rows)

    def restore_rows(self, path):
        data=load_json(path)
        if data.get('kind')!='rows' or data.get('version')!=1: raise ValueError('Это не копия строк BankDesk.')
        if data['database']!=self.config['dbname']:raise ValueError('Копия строк относится к другой базе данных.')
        table=data['table'];cols=self.columns(table);names={x['name'] for x in cols}
        if not names:raise ValueError('Сначала восстановите структуру таблицы из .dump.')
        inserted=0
        with self.connect() as c:
            c.execute("SET LOCAL lock_timeout='5s'")
            for row in data['rows']:
                if set(row)!=names:raise ValueError('Структура таблицы отличается от копии строк.')
                writable={k:v for k,v in row.items() if next(x for x in cols if x['name']==k)['generated']=='NEVER'}
                q=sql.SQL('INSERT INTO {} ({}) OVERRIDING SYSTEM VALUE VALUES ({}) ON CONFLICT DO NOTHING').format(sql.Identifier('public',table),sql.SQL(', ').join(map(sql.Identifier,writable)),sql.SQL(', ').join(sql.Placeholder() for _ in writable))
                inserted+=c.execute(q,list(writable.values())).rowcount
            # Sequence values must not collide after restoring previously removed IDs.
            for column in cols:
                seq=c.execute('SELECT pg_get_serial_sequence(%s,%s)',(sql.Identifier('public',table).as_string(c),column['name'])).fetchone()[0]
                if seq:
                    maximum=c.execute(sql.SQL('SELECT MAX({}) FROM {}').format(sql.Identifier(column['name']),sql.Identifier('public',table))).fetchone()[0]
                    if maximum is not None:
                        current=c.execute(sql.SQL('SELECT last_value FROM {}').format(sql.Identifier(*seq.replace('"','').split('.')))).fetchone()[0]
                        c.execute('SELECT setval(%s,%s,true)',(seq,max(int(maximum),current)))
        return inserted,len(data['rows'])-inserted

    def pg_tool(self, name):
        folder=Path(self.config.get('pg_bin','C:/Program Files/PostgreSQL/18/bin'))
        path=folder/(name+'.exe' if os.name=='nt' else name)
        if not path.exists():raise ValueError(f'Не найден {path}. Укажите папку bin PostgreSQL в подключении.')
        return str(path)

    def pg_run(self, name, args, dbname=None):
        env=dict(os.environ,PGPASSWORD=self.config.get('password',''),PGCLIENTENCODING='UTF8')
        cmd=[self.pg_tool(name),'-h',self.config['host'],'-p',str(self.config['port']),'-U',self.config['user'],'--no-password',*args]
        result=subprocess.run(cmd,capture_output=True,encoding='utf-8',errors='replace',env=env,timeout=600,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise RuntimeError(result.stderr.strip() or f'{name}: код {result.returncode}')
        return result.stdout

    def backup(self, path, table=None):
        args=['-d',self.config['dbname'],'-Fc','--no-owner','--no-privileges','-f',str(path)]
        if table: args+=['-t','public.'+'"'+table.replace('"','""')+'"']
        self.pg_run('pg_dump',args)
        write_json(str(path)+'.json',{'kind':'table' if table else 'database','table':table,'database':self.config['dbname']})
        return str(path)

    def restore_table(self,path):
        meta=load_json(str(path)+'.json',{})
        if meta.get('kind')!='table':raise ValueError('Нужна копия одной таблицы и соседний файл .dump.json.')
        self.pg_run('pg_restore',['-d',self.config['dbname'],'--clean','--if-exists','--no-owner','--no-privileges','--single-transaction','--exit-on-error',str(path)])
        return meta['table']

    def restore_database(self,path,new_name):
        valid_name(new_name)
        if new_name==self.config['dbname']:raise ValueError('Выберите новое имя базы для восстановления.')
        with self.connect('postgres',autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(new_name)))
        try:
            self.pg_run('pg_restore',['-d',new_name,'--no-owner','--no-privileges','--single-transaction','--exit-on-error',str(path)])
        except Exception as e:
            raise RuntimeError(f'Восстановление не завершено. Создана база {new_name}; исходная база не менялась.\n{e}') from e
        return new_name

    def export(self, query, params, path):
        path=Path(path);count=0
        with self.connect() as c:
            c.execute('SET TRANSACTION READ ONLY')
            c.execute("SET LOCAL statement_timeout='120s'")
            with c.cursor(name='bankdesk_export') as cur:
                cur.execute(query,params or None); first=cur.fetchmany(1)
                names=[d.name for d in cur.description]
                if path.suffix.lower()=='.xlsx':
                    wb=Workbook(write_only=True);ws=wb.create_sheet('Данные');ws.append(names)
                    def append(row):
                        from openpyxl.cell import WriteOnlyCell
                        cells=[]
                        for v in row:
                            if isinstance(v,(dict,list)):v=json.dumps(v,ensure_ascii=False,default=str)
                            if isinstance(v,dt.datetime) and v.tzinfo:v=v.isoformat()
                            if isinstance(v,decimal.Decimal):v=float(v) if len(v.as_tuple().digits)<=15 else str(v)
                            if isinstance(v,int) and len(str(abs(v)))>15:v=str(v)
                            if isinstance(v,(uuid.UUID,bytes)):v=str(v)
                            cell=WriteOnlyCell(ws,value=v)
                            if isinstance(v,str):cell.data_type='s'  # Never interpret data as Excel formulas.
                            cells.append(cell)
                        ws.append(cells)
                else:
                    f=path.open('w',newline='',encoding='utf-8-sig');writer=csv.writer(f,delimiter=';');writer.writerow(names)
                    def append(row):writer.writerow([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for v in row])
                try:
                    for row in first:append(row);count+=1
                    for row in cur:
                        if path.suffix.lower()=='.xlsx' and count>=1048575:raise ValueError('Превышен лимит Excel. Используйте CSV.')
                        append(row);count+=1
                    if path.suffix.lower()=='.xlsx':wb.save(path)
                finally:
                    if path.suffix.lower()!='.xlsx':f.close()
        return count
