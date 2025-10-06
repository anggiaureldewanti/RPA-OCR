import os
import threading
import time
import tkinter as tk
from tkinter import scrolledtext, messagebox 
from datetime import datetime
import importlib.util
import sys 
# --- Import Libraries for Path Configuration ---
try:
    import pytesseract 
except ImportError:
    pytesseract = None
    pass
# Diperlukan untuk konfigurasi Poppler di file OCR, dan memastikan pustaka ada
from pdf2image import convert_from_path 
# ---------------------------------------------

# Import PIL untuk menangani gambar logo
try:
    from PIL import Image, ImageTk
except ImportError:
    print("WARNING: Pillow (PIL) is not installed. Logo feature will be disabled. Please run 'pip install Pillow'")
    Image = None
    ImageTk = None

# Import semua logika OCR.
from ocr_bprm import process_bprm_document
from ocr_bpm import process_bpm_document 
from ocr_sttp import process_sttp_document 

# Import modul untuk pemantauan folder
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# =========================================================================
# KONFIGURASI PATH DINAMIS (PORTABILITAS & PERBAIKAN EXE)
# =========================================================================

# Direktori Base: Lokasi file .py atau .exe (Contoh: [RPA-OCR]/System/)
if getattr(sys, 'frozen', False):
    # Jika dijalankan sebagai .exe
    BASE_DIR = os.path.dirname(sys.executable)
else:
    # Jika dijalankan sebagai script .py
    BASE_DIR = os.path.dirname(os.path.abspath(__file__)) 

# SYSTEM_DIR: Karena app_rpa.py/exe kini berada di folder 'System', 
# maka SYSTEM_DIR adalah BASE_DIR itu sendiri.
SYSTEM_DIR = BASE_DIR

# Dapatkan direktori parent (Satu level di atas System/, yaitu [RPA-OCR])
PARENT_DIR = os.path.dirname(BASE_DIR)

# Data Root: Folder 'Data' harus sejajar dengan folder 'System' (yaitu di PARENT_DIR).
DATA_ROOT_DIR = os.path.join(PARENT_DIR, 'Data') 

# -------------------------------------------------------------------------
# PATH UNTUK BINARI OCR (TESSERACT & POPPLER) - Menggunakan SYSTEM_DIR baru
# -------------------------------------------------------------------------
TESSERACT_PATH = os.path.join(SYSTEM_DIR, "tesseract", "tesseract.exe")
POPPLER_PATH_BIN = os.path.join(SYSTEM_DIR, "poppler-25.07.0", "Library", "bin")
# -------------------------------------------------------------------------

# =========================================================================
# KONFIGURASI PATH OCR (WAJIB DILAKUKAN SEKALI SAAT STARTUP)
# =========================================================================
OCR_CONFIG_STATUS = {"Tesseract": "BELUM DIKONFIGURASI", "Poppler": "BELUM DIKONFIGURASI"}

if pytesseract:
    if os.path.exists(TESSERACT_PATH):
        try:
            pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH
            OCR_CONFIG_STATUS["Tesseract"] = "OK"
        except Exception as e:
            OCR_CONFIG_STATUS["Tesseract"] = f"GAGAL: {e}"
    else:
        OCR_CONFIG_STATUS["Tesseract"] = "ERROR: tesseract.exe tidak ditemukan di lokasi yang diharapkan."
else:
    OCR_CONFIG_STATUS["Tesseract"] = "ERROR: Pustaka pytesseract tidak terinstal."

if os.path.exists(POPPLER_PATH_BIN):
    OCR_CONFIG_STATUS["Poppler"] = "OK"
else:
    OCR_CONFIG_STATUS["Poppler"] = "ERROR: Folder bin Poppler tidak ditemukan di lokasi yang diharapkan."
# =========================================================================

# Definisikan folder data operasional berdasarkan DATA_ROOT_DIR
INPUT_BASE_DIR = os.path.join(DATA_ROOT_DIR, "INPUT")
OUTPUT_BASE_DIR = os.path.join(DATA_ROOT_DIR, "OUTPUT")
ARCHIVE_BASE_DIR = os.path.join(DATA_ROOT_DIR, "ARCHIVE")
LOGS_DIR = os.path.join(DATA_ROOT_DIR, "LOGS")

# Definisikan subfolder INPUT (Sesuai dengan permintaan Anda, ini adalah 'kamar' dokumen)
INPUT_FOLDERS = {
    "BPRM": os.path.join(INPUT_BASE_DIR, "INPUT-BPRM"),
    "BPM": os.path.join(INPUT_BASE_DIR, "INPUT-BPM"), 
    "STTP": os.path.join(INPUT_BASE_DIR, "INPUT-STTP"), 
}

# Dictionary yang memetakan jenis dokumen inti ke fungsi pemrosesan
PROCESSOR_FUNCTIONS = {
    "BPRM": process_bprm_document,
    "BPM": process_bpm_document,
    "STTP": process_sttp_document,
}

# =========================================================================
# LOGIKA PEMANTAUAN (WATCHDOG)
# =========================================================================

class MyFileHandler(FileSystemEventHandler):
    def __init__(self, log_callback):
        super().__init__()
        self.log_callback = log_callback

    def on_created(self, event):
        if not event.is_directory and event.src_path.lower().endswith('.pdf'):
            file_path = event.src_path
            file_name = os.path.basename(file_path)
            
            time.sleep(1.5) 
            
            # Mendapatkan nama folder input (e.g., INPUT-BPM)
            folder_name_key = os.path.basename(os.path.dirname(file_path))
            
            # Mengambil tipe dokumen inti (e.g., BPM)
            core_doc_type = folder_name_key.replace("INPUT-", "") 
            
            self.log_callback(f"[MONITOR] File '{file_name}' terdeteksi di {folder_name_key}.")
            
            if core_doc_type in PROCESSOR_FUNCTIONS:
                processor = PROCESSOR_FUNCTIONS[core_doc_type]
                
                def run_and_log_process():
                    # --- LOGIKA PENENTUAN PATH BARU (Hanya Dokumen Type) ---
                    # Logic ini SAMA untuk BPRM, BPM, dan STTP karena menggunakan core_doc_type.
                    
                    # Tentukan folder tujuan root (e.g., Data/OUTPUT/OUTPUT-BPM)
                    output_dir_full = os.path.join(OUTPUT_BASE_DIR, f"OUTPUT-{core_doc_type}")
                    archive_dir_full = os.path.join(ARCHIVE_BASE_DIR, f"ARCHIVE-{core_doc_type}")
                    
                    os.makedirs(output_dir_full, exist_ok=True)
                    os.makedirs(archive_dir_full, exist_ok=True)
                    # -----------------------------------------------------

                    self.log_callback(f" > Folder Tujuan Output: {os.path.basename(output_dir_full)}/")
                    
                    # Memanggil fungsi OCR dengan path root dokumen
                    result_tuple = processor(file_path, output_dir_full, archive_dir_full, self.log_callback)
                    
                    if result_tuple and isinstance(result_tuple, tuple) and len(result_tuple) == 3:
                        
                        processed_count, total_count, saved_files_count = result_tuple
                        failed_count = total_count - processed_count
                        
                        if total_count > 0:
                            self.log_callback(f"[{core_doc_type}] RINGKASAN: File '{file_name}' ({total_count} Halaman)")
                            self.log_callback(f"  > Berhasil Diproses: {processed_count} dari {total_count} Halaman")
                            self.log_callback(f"  > Gagal Deteksi: {failed_count}")
                            self.log_callback(f"  > Total File PDF Tersimpan: {saved_files_count}")
                        
                        self.log_callback("-" * 70) 
                    else:
                        self.log_callback(f"[ERROR] Fungsi {core_doc_type} mengembalikan format hasil yang salah. Diharapkan 3 nilai (processed, total, saved).")
                        self.log_callback("-" * 70) 
                        
                threading.Thread(target=run_and_log_process).start()

            else:
                self.log_callback(f"[ERROR] Folder '{folder_name_key}' tidak terkonfigurasi. File diabaikan.")

# =========================================================================
# LOGIKA GUI (TKINTER)
# =========================================================================

class AppProcessor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Robotic Process Automation (RPA) - PT INKA")
        self.geometry("800x600")
        
        self.grid_rowconfigure(3, weight=1) 
        self.grid_columnconfigure(0, weight=1)

        self.observer = None
        self.is_running = False
        self.log_history = [] 
        
        self.create_widgets()
        
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_initial_folders(self):
        """Membuat struktur folder Data/ secara otomatis jika belum ada."""
        self.log(f"[SETUP] Memeriksa/Membuat Struktur Folder di: {DATA_ROOT_DIR}")

        # 1. Buat Folder Data Utama
        os.makedirs(DATA_ROOT_DIR, exist_ok=True)
        os.makedirs(INPUT_BASE_DIR, exist_ok=True)
        os.makedirs(OUTPUT_BASE_DIR, exist_ok=True)
        os.makedirs(ARCHIVE_BASE_DIR, exist_ok=True)
        os.makedirs(LOGS_DIR, exist_ok=True)

        # 2. Buat Subfolder per Jenis Dokumen (INPUT, OUTPUT, ARCHIVE)
        # Logika ini berlaku untuk SEMUA tipe dokumen (BPRM, BPM, STTP)
        for doc_type in PROCESSOR_FUNCTIONS.keys():
            input_path_key = f"INPUT-{doc_type}"
            
            # A. Buat Folder INPUT
            input_path = os.path.join(INPUT_BASE_DIR, input_path_key)
            os.makedirs(input_path, exist_ok=True)
            self.log(f"[SETUP] Folder INPUT siap: {input_path_key}/")

            # B. Buat Folder OUTPUT dan ARCHIVE (Dasar)
            os.makedirs(os.path.join(OUTPUT_BASE_DIR, f"OUTPUT-{doc_type}"), exist_ok=True)
            os.makedirs(os.path.join(ARCHIVE_BASE_DIR, f"ARCHIVE-{doc_type}"), exist_ok=True)
        
        return True

    def create_widgets(self):
        
        # --- Frame Header Utama ---
        header_frame = tk.Frame(self, padx=10, pady=10, bg="#F0F0F0")
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1) 
        header_frame.grid_columnconfigure(1, weight=0) 

        # Baris 0: Judul Aplikasi
        app_title_label = tk.Label(header_frame, text="RPA Otomasi Dokumen Gudang BPM, BPRM, STTP, PT INKA", 
                                     font=("Arial", 14, "bold"), bg="#F0F0F0", anchor='w')
        app_title_label.grid(row=0, column=0, sticky="w", pady=(0, 5))
        
        # Baris 1: Status
        self.status_label = tk.Label(header_frame, text="STATUS: BERHENTI", fg="red", 
                                      font=("Arial", 11, "bold"), bg="#F0F0F0", anchor='w')
        self.status_label.grid(row=1, column=0, sticky="w")
        
        # Tambahkan status konfigurasi OCR di log saat aplikasi dimulai
        # self.log(f"--- Konfigurasi OCR Manual ---")
        # self.log(f"Tesseract Path Status: {OCR_CONFIG_STATUS['Tesseract']}")
        # self.log(f"Poppler Path Status: {OCR_CONFIG_STATUS['Poppler']}")
        # self.log(f"------------------------------")
        
        # Baris 2: Tombol Kontrol
        control_frame = tk.Frame(header_frame, bg="#F0F0F0")
        control_frame.grid(row=2, column=0, sticky="w", pady=(5, 0)) 
        
        self.start_button = tk.Button(control_frame, text="▶ START MONITORING", command=self.start_monitoring, 
                                       bg="#4CAF50", fg="white", font=("Arial", 10, "bold"), height=1)
        self.start_button.pack(side=tk.LEFT, padx=(0, 10)) 

        self.stop_button = tk.Button(control_frame, text="■ STOP MONITORING", command=self.stop_monitoring, 
                                       bg="#F44336", fg="white", font=("Arial", 10, "bold"), height=1)
        self.stop_button.pack(side=tk.LEFT)
        self.stop_button.config(state=tk.DISABLED) 
        
        # Logo (Pastikan file INKA.png ada di folder System/)
        self.photo_img = None 
        logo_path = os.path.join(SYSTEM_DIR, "INKA.png") 
        if Image and os.path.exists(logo_path):
            try:
                img = Image.open(logo_path)
                
                # --- LOGIKA RESIZE ---
                max_height = 60 
                original_width, original_height = img.size
                ratio = original_width / original_height
                new_width = int(max_height * ratio)
                img = img.resize((new_width, max_height), Image.Resampling.LANCZOS)

                self.photo_img = ImageTk.PhotoImage(img)
                
                logo_label = tk.Label(header_frame, image=self.photo_img, bg="#F0F0F0")
                logo_label.grid(row=0, column=1, rowspan=3, padx=(20, 0), sticky="e") 
            except Exception as e:
                self.log(f"[ERROR] Gagal memuat logo: {e}. Pastikan 'INKA.png' adalah file gambar yang valid.")

        # --- Garis Pemisah ---
        tk.Frame(self, height=2, bd=1, relief=tk.SUNKEN).grid(row=1, column=0, sticky="ew", padx=10, pady=5)

        # --- Log Area ---
        log_label = tk.Label(self, text="Log Aktivitas Pemrosesan (Real-time):", 
                              anchor='w', font=("Arial", 10, "bold"))
        log_label.grid(row=2, column=0, sticky="w", padx=10, pady=(0, 2))

        self.log_area = scrolledtext.ScrolledText(self, width=10, height=25, 
                                                   state=tk.DISABLED, font=("Consolas", 9), bg="#FAFAFA")
        self.log_area.grid(row=3, column=0, sticky="nsew", padx=10, pady=(5, 10)) 
        self.grid_rowconfigure(3, weight=1) 

        self.log("Aplikasi siap. Tekan START MONITORING untuk memulai.")

    def log(self, message):
        """Menambahkan pesan ke log area dan menyimpan ke history."""
        timestamp = time.strftime("[%Y-%m-%d %H:%M:%S]")
        full_message = f"{timestamp} {message}"
        self.log_history.append(full_message)
        
        self.after(0, self._append_log, full_message)

    def _append_log(self, full_message):
        """Fungsi internal untuk append log ke ScrolledText."""
        self.log_area.config(state=tk.NORMAL)
        self.log_area.insert(tk.END, full_message + "\n")
        self.log_area.see(tk.END)
        self.log_area.config(state=tk.DISABLED)

    def download_log(self):
        """Menyimpan riwayat log secara otomatis ke LOGS_DIR."""
        if not self.log_history:
            return

        os.makedirs(LOGS_DIR, exist_ok=True)
        
        file_datetime = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"Log_RPA_Monitor_{file_datetime}.txt"
        filepath = os.path.join(LOGS_DIR, default_filename) 

        try:
            with open(filepath, "w") as f:
                f.write("\n".join(self.log_history))
            
            messagebox.showinfo("Log Tersimpan Otomatis", 
                                 f"Log aktivitas berhasil disimpan secara otomatis di:\n{filepath}")
        except Exception as e:
            messagebox.showerror("Error", f"Gagal menyimpan log: {e}")
    
    def start_monitoring(self):
        if self.is_running:
            return

        # 1. Pastikan folder data dibuat otomatis
        if not self.create_initial_folders():
            self.log("[FATAL] Gagal membuat folder data. Periksa izin akses folder.")
            return

        # 2. Inisialisasi Watchdog Observer
        self.observer = Observer()
        event_handler = MyFileHandler(self.log)
        
        all_folders_ready = True
        for doc_type, path in INPUT_FOLDERS.items():
            if not os.path.exists(path):
                self.log(f"[FATAL] Folder input {path} tidak ditemukan.")
                all_folders_ready = False
                continue
                
            self.observer.schedule(event_handler, path, recursive=False)
            self.log(f"[MONITOR] Mulai memantau folder: INPUT-{doc_type}")

        if not all_folders_ready:
            self.log("[FATAL] Tidak dapat memulai monitoring. Mohon periksa folder INPUT.")
            return

        self.observer.start()
        self.is_running = True
        self.status_label.config(text="STATUS: BERJALAN", fg="green")
        self.start_button.config(state=tk.DISABLED)
        self.stop_button.config(state=tk.NORMAL)
        self.log("-" * 60)
        self.log("MONITORING DIMULAI! Siap menerima file di folder Data/INPUT/...")
        self.log("-" * 60)

    def stop_monitoring(self):
        if not self.is_running:
            return
            
        self.observer.stop()
        
        if self.log_history:
            self.download_log() 
            
        self.after(100, self._stop_join)

    def _stop_join(self):
        self.observer.join()
        self.is_running = False
        self.status_label.config(text="STATUS: BERHENTI", fg="red")
        self.start_button.config(state=tk.NORMAL)
        self.stop_button.config(state=tk.DISABLED)
        self.log("-" * 60)
        self.log("MONITORING DIHENTIKAN.")
        self.log("-" * 60)

    def on_closing(self):
        """Aksi saat pengguna mencoba menutup jendela."""
        if self.is_running:
            messagebox.showwarning("Peringatan", "Monitoring sedang berjalan. Mohon STOP terlebih dahulu.")
            return

        self.destroy()

if __name__ == "__main__":
    app = AppProcessor()
    app.mainloop()