import os
from dotenv import load_dotenv
from langchain_ollama import OllamaLLM
from langchain_community.utilities import SQLDatabase
from langchain_experimental.sql import SQLDatabaseChain
from langchain.prompts import PromptTemplate, ChatPromptTemplate

# Load .env
load_dotenv()

# MySQL connection string dari ENV
mysql_url = (
    f"mysql+mysqlconnector://{os.getenv('MYSQL_USER')}:"
    f"{os.getenv('MYSQL_PASSWORD')}@"
    f"{os.getenv('MYSQL_HOST')}/"
    f"{os.getenv('MYSQL_DB')}"
)

# Connect ke database
db = SQLDatabase.from_uri(mysql_url)

# Ambil struktur lengkap tabel (DDL + relasi jika ada)
schema_info = ""
tables_info = db.get_usable_table_names()
for table in tables_info:
    try:
        table_schema = db.get_table_info(table)  # ini biasanya berupa CREATE TABLE
        schema_info += f"{table_schema}\n\n"
    except Exception as e:
        print(f"⚠️ Gagal ambil schema {table}: {e}")

# Alias map istilah bebas → nama tabel
alias_map = {
    "influencer": "tbl_influencer",
    # "user": "tbl_member",
    # "contest": "tbl_contest"
}

# Custom prompt dengan schema lengkap
_CUSTOM_PROMPT = f"""
You are an expert MySQL assistant.
Here is the database schema with full table definitions:
{schema_info}

Given an input question, create a syntactically correct MySQL query.
- Only output the SQL query.
- Do not include explanations.
- Do not use markdown formatting.
- Use LIMIT 5 if user asks for sample rows.
- Use the table names as defined above, do not guess other names.

Question: {{input}}
SQLQuery:
"""

PROMPT = PromptTemplate(input_variables=["input"], template=_CUSTOM_PROMPT)

# LLM pakai Ollama mistral
llm = OllamaLLM(model="mistral")

# Buat SQLDatabaseChain
db_chain = SQLDatabaseChain.from_llm(
    llm,
    db,
    prompt=PROMPT,
    verbose=True,
    return_direct=True,
    top_k=5
)

# Prompt tambahan untuk humanisasi jawaban
humanize_prompt = ChatPromptTemplate.from_template("""
Kamu adalah asisten yang menjawab dengan bahasa manusia.
Berikut hasil query SQL: {sql_result}
Ubah menjadi jawaban natural dalam bahasa Indonesia, ringkas dan jelas.
""")

def humanize_answer(sql_result: str) -> str:
    return llm.invoke(humanize_prompt.format(sql_result=sql_result))

# Fungsi untuk mengganti istilah bebas dengan nama tabel
def preprocess_input(user_input: str) -> str:
    for k, v in alias_map.items():
        user_input = user_input.replace(k, v)
    return user_input

# Contoh query
user_query = "Ambil 5 data influencer random, tampilkan inf_fullname, inf_id, inf_email, yang emailnya mengandung kata aljawad"
processed_query = preprocess_input(user_query)

# Jalankan query → SQL → DB
result = db_chain.invoke(processed_query)

print("\nJawaban manusia:")
print(humanize_answer(result))
