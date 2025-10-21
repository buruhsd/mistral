import os
from dotenv import load_dotenv
from langchain_ollama import OllamaLLM
from langchain_community.utilities import SQLDatabase
import pymysql
import re
from tabulate import tabulate

# 🔹 Load .env
load_dotenv()

# 🔹 MySQL connection string
mysql_url = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:"
    f"{os.getenv('MYSQL_PASSWORD')}@{os.getenv('MYSQL_HOST')}/"
    f"{os.getenv('MYSQL_DB')}"
)

# 🔹 Connect DB
db = SQLDatabase.from_uri(mysql_url)

# 🔹 Init LLM
llm = OllamaLLM(model="deepseek-r1")

def clean_sql_response(response):
    """
    Bersihkan response dari LLM untuk ekstrak query SQL murni
    """
    # Hilangkan semua text setelah query SQL pertama
    lines = response.strip().split('\n')
    sql_lines = []
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # Hentikan jika menemukan komentar atau penjelasan
        if line.lower().startswith(('this query', '--', '/*', '#')):
            break
            
        # Tambahkan line jika mengandung keyword SQL
        if any(keyword in line.upper() for keyword in ['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'CREATE', 'ALTER', 'DROP']):
            sql_lines.append(line)
            # Jika line sudah berakhir dengan ;, berhenti
            if line.endswith(';'):
                break
        elif sql_lines:  # Jika sudah mulai mengumpulkan SQL, lanjutkan
            sql_lines.append(line)
            if line.endswith(';'):
                break
    
    # Gabungkan lines
    if sql_lines:
        sql_query = ' '.join(sql_lines)
        # Pastikan berakhir dengan ;
        if not sql_query.endswith(';'):
            sql_query += ';'
        return sql_query
    
    # Fallback: ambil baris pertama dan bersihkan
    first_line = lines[0].strip()
    if ';' in first_line:
        first_line = first_line.split(';')[0] + ';'
    return first_line

def format_query_result(result, query_type="SELECT"):
    """
    Format hasil query SQL ke bahasa manusia yang mudah dibaca
    """
    if not result or "Error" in str(result):
        return result
    
    try:
        # Jika hasil adalah string biasa (bukan tabel)
        if not isinstance(result, str) or '\t' not in result:
            if query_type.upper() == "COUNT":
                return f"📊 **Jumlah total record: {result}**"
            elif query_type.upper() == "SELECT" and len(str(result)) < 100:
                return f"✅ **Hasil:** {result}"
            else:
                return f"📋 **Data:** {result}"
        
        # Parse hasil tabel (format tab-separated)
        lines = result.strip().split('\n')
        if len(lines) < 2:
            return f"📋 **Data:** {result}"
        
        # Ambil header dan data
        headers = lines[0].split('\t')
        data_rows = []
        
        for line in lines[1:]:
            if line.strip():
                row_data = line.split('\t')
                # Pastikan jumlah kolom sama dengan header
                while len(row_data) < len(headers):
                    row_data.append('')
                while len(row_data) > len(headers):
                    row_data.pop()
                data_rows.append(row_data)
        
        # Format menggunakan tabulate untuk tampilan tabel yang rapi
        if data_rows:
            table = tabulate(data_rows, headers=headers, tablefmt="grid")
            return f"📊 **Hasil Query:**\n{table}\n\n📈 **Total baris:** {len(data_rows)}"
        else:
            return "❌ **Tidak ada data yang ditemukan**"
            
    except Exception as e:
        return f"📋 **Data mentah:** {result}"

def generate_human_response(question, sql_query, db_result):
    """
    Generate jawaban dalam bahasa manusia yang natural berdasarkan hasil query
    """
    # Prompt untuk menghasilkan jawaban manusiawi
    human_prompt = f"""
Berdasarkan pertanyaan dan hasil database berikut, berikan jawaban dalam bahasa Indonesia yang natural dan mudah dimengerti.

Pertanyaan: {question}
Query SQL yang digunakan: {sql_query}
Hasil dari database: {db_result}

Jawablah dalam bahasa Indonesia yang sopan dan informatif. Jelaskan hasilnya seolah-olah Anda sedang berbicara dengan manusia. Jika ada data, jelaskan apa yang ditemukan. Jika tidak ada data, sampaikan dengan baik.

Jawaban:
"""
    
    try:
        human_response = llm.invoke(human_prompt).strip()
        return human_response
    except Exception as e:
        # Fallback response jika LLM error
        return f"Saya telah menjalankan query untuk pertanyaan Anda. Hasilnya: {db_result}"

def sql_assistant(question, human_mode=False):
    """
    Assistant SQL dengan opsi output manusiawi
    """
    prompt = f"""
Instruction: HANYA output query SQL tanpa penjelasan apapun.
JANGAN tambahkan teks, komentar, atau penjelasan setelah query.
HANYA output query SQL yang valid dan diakhiri dengan titik koma.

Database tables: 
- tbl_influencer (kolom: inf_id, inf_firstname, inf_lastname, inf_email, dll)
- tbl_profile (kolom: profile_id, inf_id, profile_username, dll) 
- tbl_tribe_user_invoice (kolom: invoice_id, user_id, tribe_profile_id, dll)

Pertanyaan: {question}

Query SQL:
"""
    
    try:
        # Dapatkan response dari LLM
        response = llm.invoke(prompt).strip()
        print(f"📋 Raw LLM Response: {response}")
        
        # Bersihkan response untuk dapatkan SQL murni
        sql_query = clean_sql_response(response)
        print(f"🔧 Cleaned SQL: {sql_query}")
        
        # Validasi dasar
        if not sql_query or not sql_query.strip():
            error_msg = "Tidak ada query yang dihasilkan oleh AI"
            return error_msg if human_mode else f"❌ **Error:** {error_msg}"
            
        if not sql_query.upper().startswith(('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'WITH')):
            error_msg = f"Bukan query SQL yang valid: {sql_query}"
            return error_msg if human_mode else f"❌ **Error:** {error_msg}"
        
        # Jalankan query
        raw_result = db.run(sql_query)
        print(f"📁 Raw DB Result: {raw_result}")
        
        if human_mode:
            # Generate jawaban manusiawi
            human_result = generate_human_response(question, sql_query, raw_result)
            return human_result
        else:
            # Format hasil teknis
            human_result = format_human_readable(raw_result, question, sql_query)
            return human_result
        
    except Exception as e:
        error_msg = f"Terjadi error: {str(e)}"
        return error_msg if human_mode else f"❌ **Error:** {str(e)}"

def format_human_readable(result, question, sql_query):
    """
    Format hasil ke bahasa manusia dengan penjelasan kontekstual
    """
    # Deteksi jenis query berdasarkan pertanyaan
    question_lower = question.lower()
    
    if "jumlah" in question_lower or "berapa" in question_lower or "count" in sql_query.upper():
        # Query COUNT
        count_value = str(result).strip()
        if count_value.isdigit():
            return f"📊 **Informasi:** Terdapat **{count_value} record** dalam database"
        else:
            return f"📊 **Jumlah:** {result}"
    
    elif "tampilkan" in question_lower or "lihat" in question_lower or "show" in question_lower:
        # Query SELECT untuk menampilkan data
        if "tidak ada data" in str(result).lower() or "empty" in str(result).lower():
            return "❌ **Hasil:** Tidak ada data yang ditemukan berdasarkan kriteria tersebut"
        
        lines = str(result).strip().split('\n')
        if len(lines) > 1:
            num_records = len(lines) - 1  # minus header
            if num_records == 1:
                return f"✅ **Ditemukan 1 record:**\n{result}"
            else:
                return f"✅ **Ditemukan {num_records} record:**\n{result}"
        else:
            return f"✅ **Data:** {result}"
    
    elif "nama" in question_lower and "email" in question_lower:
        # Khusus query nama dan email
        return f"👤 **Data Kontak:**\n{result}"
    
    else:
        # Default formatting
        return format_query_result(result)

def manual_query_test():
    """
    Test query manual untuk memastikan koneksi database berfungsi
    """
    test_queries = [
        ("SELECT * FROM tbl_influencer LIMIT 1;", "SELECT"),
        ("SELECT inf_firstname, inf_email FROM tbl_influencer LIMIT 3;", "SELECT"),
        ("SELECT COUNT(*) as total FROM tbl_influencer;", "COUNT"),
    ]
    
    print("🧪 TESTING MANUAL QUERIES")
    print("=" * 60)
    
    for query, query_type in test_queries:
        print(f"\n🔍 Manual Query: {query}")
        try:
            result = db.run(query)
            formatted_result = format_query_result(result, query_type)
            print(f"✅ Hasil Terformat:\n{formatted_result}")
        except Exception as e:
            print(f"❌ Error: {e}")

def llm_query_test():
    """
    Test query melalui LLM dengan format manusiawi
    """
    test_queries = [
        "tampilkan 1 record dari tbl_influencer",
        "tampilkan nama depan dan email dari tbl_influencer, limit 3",
        "berapa jumlah record di tabel influencer",
        "tampilkan semua kolom dari tbl_profile limit 2",
        "tampilkan username dan fullname dari tbl_profile",
        "berapa total influencer yang terdaftar",
        "tampilkan data influencer beserta emailnya",
    ]
    
    print("\n🤖 TESTING LLM-GENERATED QUERIES (HUMAN READABLE)")
    print("=" * 60)
    
    for i, question in enumerate(test_queries, 1):
        print(f"\n{'='*50}")
        print(f"🔍 [{i}] Question: {question}")
        print(f"{'='*50}")
        
        result = sql_assistant(question, human_mode=False)
        print(f"✅ Result:\n{result}")

def interactive_human_mode():
    """
    Mode interaktif dengan jawaban bahasa manusia yang natural
    """
    print("\n💬 MODE INTERAKTIF (JAWABAN MANUSIA)")
    print("=" * 60)
    print("Ketik pertanyaan tentang database (atau 'quit' untuk keluar):")
    print("Contoh: 'berapa jumlah influencer yang terdaftar?'")
    print("Contoh: 'tampilkan data influencer terbaru'")
    print("=" * 60)
    
    while True:
        try:
            question = input("\n🤔 Pertanyaan Anda: ").strip()
            
            if question.lower() in ['quit', 'exit', 'keluar', 'q']:
                print("\n👋 Terima kasih! Sampai jumpa lagi!")
                break
                
            if not question:
                print("💡 Silakan ketik pertanyaan tentang data influencer...")
                continue
                
            print("🔄 Memproses pertanyaan Anda...")
            
            # Gunakan mode manusiawi
            result = sql_assistant(question, human_mode=True)
            
            print(f"\n{'💡' * 3} JAWABAN {'💡' * 3}")
            print("=" * 50)
            print(result)
            print("=" * 50)
            
            # Tawarkan untuk melihat query SQL (opsional)
            if "ingintahu" not in question.lower() and "query" not in question.lower():
                see_sql = input("\n🔧 Mau lihat query SQL yang digunakan? (y/n): ").strip().lower()
                if see_sql in ['y', 'ya', 'yes']:
                    # Jalankan lagi tanpa human_mode untuk melihat SQL
                    print("📋 Query SQL yang digunakan:")
                    technical_result = sql_assistant(question, human_mode=False)
                    print(technical_result)
            
        except KeyboardInterrupt:
            print("\n\n👋 Terima kasih! Program dihentikan.")
            break
        except Exception as e:
            print(f"❌ Maaf, terjadi error: {e}")

def interactive_technical_mode():
    """
    Mode interaktif technical untuk yang ingin melihat query SQL
    """
    print("\n🔧 MODE INTERAKTIF (TEKNICAL)")
    print("=" * 60)
    print("Mode ini menampilkan query SQL dan hasil teknis")
    
    while True:
        try:
            question = input("\n🤔 Pertanyaan SQL: ").strip()
            
            if question.lower() in ['quit', 'exit', 'keluar']:
                print("👋 Sampai jumpa!")
                break
                
            if not question:
                continue
                
            print("⏳ Memproses...")
            result = sql_assistant(question, human_mode=False)
            print(f"\n✅ **Hasil:**\n{result}")
            
        except KeyboardInterrupt:
            print("\n👋 Sampai jumpa!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")

if __name__ == "__main__":
        interactive_human_mode()