import os
import re
import shutil
from collections import defaultdict
from pypdf import PdfReader, PdfWriter
from pdf2image import convert_from_path
import pytesseract
from PIL import Image

# Tentukan direktori tempat file Python OCR ini berada (yaitu folder System/)
CURRENT_SYSTEM_DIR = os.path.dirname(os.path.abspath(__file__))

# =========================================================================
# KONFIGURASI PATH APLIKASI EKSTERNAL (Tesseract dan Poppler)
# Menggunakan path relatif dari folder System/ untuk portabilitas
# =========================================================================

# 1. Path ke Tesseract
tesseract_path = os.path.join(CURRENT_SYSTEM_DIR, "tesseract", "tesseract.exe")
try:
    pytesseract.pytesseract.tesseract_cmd = tesseract_path
except Exception:
    # Ini akan mencegah crash jika path tesseract belum ada, error akan muncul saat OCR
    pass 

# 2. Path ke Poppler Binaries (Diperlukan oleh pdf2image)
# Path ini disesuaikan berdasarkan struktur Poppler Anda: [CURRENT_SYSTEM_DIR]/poppler-25.07.0/Library/bin
poppler_path = os.path.join(CURRENT_SYSTEM_DIR, "poppler-25.07.0", "Library", "bin")

# =========================================================================
# FUNGSI BANTUAN OCR
# =========================================================================

def _ocr_with_rotation(image, pattern):
    """Coba OCR dengan rotasi 0, 90, 180, 270 derajat"""
    for angle in [0, 90, 180, 270]:
        rotated = image.rotate(angle, expand=True)
        # Ambil bagian atas kanan gambar untuk deteksi ID
        cropped = rotated.crop((int(rotated.width * 0.70), 0, rotated.width, int(rotated.height * 0.15)))
        gray = cropped.convert("L")
        # Menggunakan PSM 6 (Assume a single uniform block of text)
        text = pytesseract.image_to_string(gray, config="--psm 6")

        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            # Mengambil group 2 yang berisi ID (e.g., (\d{10}))
            return match.group(2)
        # fallback: angka 10 digit jika pola spesifik gagal
        match_digits = re.search(r"\d{10}", text)
        if match_digits:
            return match_digits.group(0)
    return None

# =========================================================================
# FUNGSI UTAMA PEMROSESAN STTP
# =========================================================================

def process_sttp_document(input_file_path, base_output_dir, base_archive_dir, log_callback):
    """
    Fungsi Utama untuk memproses satu file STTP.
    
    Mengembalikan: (jumlah_halaman_berhasil_diproses, total_halaman, jumlah_file_pdf_tersimpan)
    """
    DOC_TYPE = "STTP"
    original_file_name = os.path.basename(input_file_path)
    original_base_name = os.path.splitext(original_file_name)[0]

    # Inisialisasi penghitung
    total_pages = 0
    total_files_saved = 0 # Penghitung baru untuk file PDF yang berhasil dibuat
    
    log_callback(f"[{DOC_TYPE}] Memproses: {original_file_name}")
    
    try:
        # Konversi PDF ke gambar untuk OCR (dengan DPI 300) menggunakan path Poppler dinamis
        images = convert_from_path(input_file_path, dpi=300, poppler_path=poppler_path)
        total_pages = len(images) # Dapatkan total halaman
    except Exception as e:
        log_callback(f"[ERROR {DOC_TYPE}] Gagal membuka/mengkonversi file {input_file_path}: {e}")
        return (0, 0, 0) # Kembalikan 3 nilai

    groups = defaultdict(list)
    unmatched_pages = [] # Daftar halaman yang gagal deteksi, untuk pemisahan
    
    # Pola Regex untuk mendeteksi ID STTP (NO. DOK : 10 digit)
    pattern = r"(NO\.\s*DOK\s*:[\s\n]*)(\d{10})"
    
    for page_num, image in enumerate(images):
        detected_id = _ocr_with_rotation(image, pattern)

        # Memperketat validasi ID menjadi 10 digit
        if detected_id and len(detected_id) == 10:
            # ID terdeteksi: tambahkan ke grup ID tersebut
            groups[detected_id].append(page_num)
        else:
            # ID GAGAL deteksi: tambahkan ke daftar UNMATCHED (untuk dipisah)
            unmatched_pages.append(page_num)
            log_callback(f"[WARN {DOC_TYPE}] Halaman {page_num+1}: Gagal deteksi ID.")

    # 1. Tulis File Output
    processed_pages = 0 
    # PERBAIKAN: Gunakan jalur output lengkap yang disediakan oleh app_rpa.py
    output_folder = base_output_dir 
    os.makedirs(output_folder, exist_ok=True)
    
    try:
        with open(input_file_path, "rb") as f:
            reader = PdfReader(f)
            
            # --- Bagian A: Menulis Halaman yang Berhasil Terdeteksi (ID Unik) ---
            for doc_id, pages in groups.items():
                writer = PdfWriter()
                for idx in pages:
                    writer.add_page(reader.pages[idx])
                
                # Nama file: STTP-ID.pdf
                file_name = f"{DOC_TYPE}-{doc_id}.pdf"
                output_file = os.path.join(output_folder, file_name)
                
                with open(output_file, "wb") as out_f:
                    writer.write(out_f)

                processed_pages += len(pages) # Hitung halaman yang berhasil diproses
                total_files_saved += 1
                log_callback(f"Output Tersimpan: {output_file}")
            
            # --- Bagian B: Menulis Halaman Gagal Deteksi (UNMATCHED) menjadi file individual ---
            for page_idx in unmatched_pages:
                writer = PdfWriter()
                # Tambahkan hanya halaman yang gagal deteksi
                writer.add_page(reader.pages[page_idx]) 
                
                # Nama file: UNMATCHED - NAMA_FILE_ASLI - Page_X.pdf
                page_num = page_idx + 1 # Sesuaikan dengan 1-based index
                file_name = f"UNMATCHED - {original_base_name} - Page_{page_num}.pdf"
                output_file = os.path.join(output_folder, file_name)
                
                with open(output_file, "wb") as out_f:
                    writer.write(out_f)
                
                total_files_saved += 1
                log_callback(f"[INFO {DOC_TYPE}] Halaman Gagal Deteksi Tersimpan ke: {output_file}")


    except Exception as e:
        log_callback(f"[FATAL {DOC_TYPE}] Gagal menulis file output: {e}")
        # Kembalikan hitungan yang berhasil sebelum error
        return (processed_pages, total_pages, total_files_saved)

    # 2. Pindahkan File Input ke ARSIP
    try:
        # PERBAIKAN: Gunakan jalur archive lengkap yang disediakan oleh app_rpa.py
        archive_dir = base_archive_dir
        os.makedirs(archive_dir, exist_ok=True)
        shutil.move(input_file_path, os.path.join(archive_dir, original_file_name))
        log_callback(f"[ARSIP {DOC_TYPE}] File input dipindahkan ke {os.path.basename(archive_dir)}/")
    except Exception as e:
        log_callback(f"[ERROR {DOC_TYPE}] Gagal memindahkan file ke arsip: {e}")
        
    # 3. KEMBALIAN BARU (3 nilai: halaman berhasil, total halaman, total file tersimpan)
    return (processed_pages, total_pages, total_files_saved)