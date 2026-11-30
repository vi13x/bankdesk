"""Local GGUF inference through a private llama.cpp process."""
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.request
from core import ROOT, DATA, read_query


class LocalAssistant:
    def __init__(self):
        self.process=None; self.port=None; self.key=secrets.token_urlsafe(24)
        self.lock=threading.Lock();self.log=None

    def request(self, route, payload=None, timeout=300):
        req=urllib.request.Request(f'http://127.0.0.1:{self.port}{route}',
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={'Content-Type':'application/json','Authorization':'Bearer '+self.key})
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req,timeout=timeout) as response:return json.load(response)

    def start(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:return
            folder=ROOT/'local_model'
            candidates=list(folder.rglob('llama-server.exe'))
            models=list(folder.glob('*.gguf'))
            if not candidates or not models:raise RuntimeError('Не найдены локальная модель или llama-server.exe в папке local_model рядом с приложением.')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));self.port=sock.getsockname()[1]
            self.log=(DATA/'model.log').open('w',encoding='utf-8')
            self.process=subprocess.Popen([str(candidates[0]),'-m',str(models[0]),'--host','127.0.0.1',
                '--port',str(self.port),'--api-key',self.key,'-c','8192','-ngl','0','-t',str(min(8,max(2,(os.cpu_count() or 4)//2))),
                '--parallel','1'],stdout=self.log,stderr=self.log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            for _ in range(120):
                if self.process.poll() is not None:raise RuntimeError('Модель не запустилась. Подробности: data/model.log')
                try:
                    self.request('/health',timeout=2);return
                except Exception:time.sleep(.5)
            self.stop();raise TimeoutError('Модель не успела загрузиться за 60 секунд.')

    def generate(self,question,schema,previous_error=''):
        self.start()
        prompt='''You write PostgreSQL SELECT queries for a bank database. Return only JSON with keys sql and explanation.
Use only the exact tables and columns in the supplied schema. Always qualify physical tables with public.
Never modify data, create objects, call system functions or invent columns. Use single quotes for string values.
Compute answers with SQL aggregates, not mentally. For money in different currencies GROUP BY currency.
CRITICAL: employees has NO first_name, NO last_name, NO name. users has NO names either.
Names exist ONLY in passports. Join public.passports AS p ON p.id = e.passport_id to obtain employee names.
ФИО means the full name: last_name, first_name AND patronymic together, not just first_name.
For a letter anywhere in ФИО use concat_ws(' ',p.last_name,p.first_name,p.patronymic) ILIKE '%letter%'.
Russian letter а is Cyrillic, not Latin a. зарплата/зп means employees.salary; работники means employees.
For users, join public.passports AS p ON p.id = u.passport_id. Never guess a column.
Status for successful transactions is 'Успешно'.
Do not use a birth date: the bank schema has no birth date. Ask for clarification with empty sql when needed.
Give a short Russian explanation. SQL must be PostgreSQL syntax. No markdown.
Examples:
Question: Сколько работников имеют зп выше 4000 рублей и имеют а в ФИО?
Answer: {"sql":"SELECT COUNT(*) AS employee_count FROM public.employees AS e JOIN public.passports AS p ON p.id=e.passport_id WHERE e.salary > 4000 AND concat_ws(' ',p.last_name,p.first_name,p.patronymic) ILIKE '%а%'", "explanation":"Количество сотрудников с зарплатой выше 4000 и буквой а в полном ФИО."}
Question: Покажи 3 сотрудников с самой высокой зарплатой.
Answer: {"sql":"SELECT e.id, p.last_name, p.first_name, e.department, e.salary FROM public.employees AS e JOIN public.passports AS p ON p.id=e.passport_id ORDER BY e.salary DESC, e.id LIMIT 3", "explanation":"Три сотрудника с наибольшей зарплатой."}
Question: Сколько клиентов в каждой стране?
Answer: {"sql":"SELECT c.name, COUNT(*) AS client_count FROM public.users AS u JOIN public.passports AS p ON p.id=u.passport_id JOIN public.countries AS c ON c.id=p.country_id GROUP BY c.id,c.name ORDER BY client_count DESC", "explanation":"Количество клиентов по странам."}
Question: Средняя зарплата по отделам.
Answer: {"sql":"SELECT department, ROUND(AVG(salary),2) AS average_salary FROM public.employees GROUP BY department ORDER BY average_salary DESC", "explanation":"Средняя зарплата каждого отдела."}
Question: Найди клиентов с успешными транзакциями.
Answer: {"sql":"SELECT u.id, u.phone_number, u.email FROM public.users AS u WHERE EXISTS (SELECT 1 FROM public.transactions AS t WHERE t.user_id=u.id AND t.status='Успешно') ORDER BY u.id", "explanation":"Клиенты, у которых есть хотя бы одна успешная транзакция."}
Question: Покажи фамилии клиентов.
Answer: {"sql":"SELECT u.id, p.last_name, p.first_name FROM public.users AS u JOIN public.passports AS p ON p.id=u.passport_id ORDER BY u.id", "explanation":"Имена клиентов из связанных паспортов."}
SCHEMA:\n'''+schema
        content=question+('\nPrevious attempt failed. Correct this error: '+previous_error if previous_error else '')
        if re.search(r'фио|имен|фамил|отчеств',question,re.I):
            content+='\nSchema reminder: names are in public.passports, never in employees/users. JOIN passports using passport_id. ФИО includes last_name, first_name, patronymic. Use ILIKE for case-insensitive text matching.'
        result=self.request('/v1/chat/completions',{'model':'local','messages':[{'role':'system','content':prompt},{'role':'user','content':content}],
            'temperature':0,'max_tokens':1200,'response_format':{'type':'json_object'},'stream':False})
        text=result['choices'][0]['message']['content']
        data=json.loads(text)
        query=data.get('sql','').strip()
        if not query:raise ValueError(data.get('explanation','Уточните вопрос.'))
        return read_query(query),str(data.get('explanation',''))

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:self.process.kill()
        self.process=None
        if self.log:self.log.close();self.log=None
