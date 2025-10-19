# ==============================================================================
#                 FERRAMENTONA MOODLE - FACULDADE CERRADO
# ==============================================================================
# Autor: MKSA
# Versão: 2.4 (Matrículas em Lote)
# Descrição: Versão com a aba 'Matrículas' modificada para aceitar múltiplos IDs
#            de alunos e múltiplos IDs de disciplinas simultaneamente, usando
#            listas separadas por vírgula para ambos os campos.
#
# Pré-requisito: pip install requests
# ==============================================================================

# === INÍCIO: IMPORTAÇÕES ===
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, font, simpledialog
import requests
import os
import json
import threading
import webbrowser
import hashlib
import binascii
# === FIM: IMPORTAÇÕES ===

# === INÍCIO: CONFIGURAÇÃO E TEMAS ===
CONFIG_FILE = "moodle_tools_config.json"
STUDENT_ROLE_ID = 5  # ID padrão para o papel de "Estudante"

# --- DEFINIÇÕES VISUAIS ---
THEME_LIGHT = {
    "primary": "#5a2d82", "secondary": "#4a1f6e", "accent": "#f39c12",
    "accent_active": "#e67e22", "background": "#f0f0f0", "text": "#333333",
    "light_text": "#ffffff", "entry_bg": "#ffffff", "log_bg": "#ffffff",
    "success": "green", "fail": "red", "warn": "#E67E22", "info": "#5a2d82"
}
THEME_DARK = {
    "primary": "#c6aee1", "secondary": "#2d3436", "accent": "#f39c12",
    "accent_active": "#e67e22", "background": "#424242", "text": "#f0f0f0",
    "light_text": "#ffffff", "entry_bg": "#626262", "log_bg": "#333333",
    "success": "#2ecc71", "fail": "#e74c3c", "warn": "#f39c12", "info": "#c6aee1"
}
# === FIM: CONFIGURAÇÃO E TEMAS ===

# === INÍCIO: GERENCIADOR DE SENHA ===
PASSWORD_ITERATIONS = 200_000
DEFAULT_PASSWORD = "774949"  # senha padrão inicial

def _derive_key(password: str, salt: bytes, iterations: int = PASSWORD_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations, dklen=32)

def set_password_in_config(config: dict, plain_password: str):
    salt = os.urandom(16)
    dk = _derive_key(plain_password, salt)
    config['password_salt_hex'] = binascii.hexlify(salt).decode('ascii')
    config['password_hash_hex'] = binascii.hexlify(dk).decode('ascii')
    config['password_iters'] = PASSWORD_ITERATIONS

def has_password(config: dict) -> bool:
    return bool(config.get('password_salt_hex') and config.get('password_hash_hex'))

def verify_password(config: dict, plain_password: str) -> bool:
    try:
        salt = binascii.unhexlify(config['password_salt_hex'])
        iters = int(config.get('password_iters', PASSWORD_ITERATIONS))
        expected = binascii.unhexlify(config['password_hash_hex'])
        return _derive_key(plain_password, salt, iterations=iters) == expected
    except Exception:
        return False

class PasswordDialog:
    """Dialog modal para validar senha antes de abrir a aplicação.
       Se não houver senha configurada, grava a senha padrão 774949.
    """
    def __init__(self, root, config: dict):
        self.root = root
        self.config = config

    def _ask(self, title, prompt):
        return simpledialog.askstring(title, prompt, show="*")

    def run(self) -> bool:
        self.root.withdraw()

        # Se não houver senha salva, grava a padrão e já entra no fluxo de validação
        if not has_password(self.config):
            set_password_in_config(self.config, DEFAULT_PASSWORD)
            try:
                with open(CONFIG_FILE, 'w') as f:
                    json.dump(self.config, f, indent=4)
            except Exception:
                pass

        attempts = 3
        while attempts > 0:
            pw = self._ask("Autenticação", f"Digite a senha (tentativas restantes: {attempts}):")
            if pw is None:
                return False
            if verify_password(self.config, pw):
                break
            attempts -= 1
            messagebox.showerror("Senha incorreta", "Senha inválida.")
        if attempts == 0:
            return False

        self.root.deiconify()
        return True
# === FIM: GERENCIADOR DE SENHA ===

# === INÍCIO: CLASSE CENTRAL DE API ===
class MoodleAPI:
    def __init__(self, url, token):
        self.moodle_url = url
        self.token = token

    def set_token(self, token):
        self.token = token

    def call_api(self, function_name, params, log_callback=None, timeout=180):
        if not self.token:
            if log_callback: log_callback("ERRO: O Token de API não foi configurado.", 'FAIL')
            return "API_ERROR"

        base_params = {'wstoken': self.token, 'wsfunction': function_name, 'moodlewsrestformat': 'json'}
        all_params = {**base_params, **params}
        rest_api_url = f"{self.moodle_url}/webservice/rest/server.php"

        try:
            response = requests.post(rest_api_url, params=all_params, timeout=timeout)
            response.raise_for_status()
            data = response.json()

            if isinstance(data, dict) and 'exception' in data:
                message = data.get('message', '')
                if 'Message was not sent' in message:
                    if log_callback: log_callback("AVISO: Ação concluída, mas o e-mail de boas-vindas não foi enviado.", 'WARN')
                    return []
                msg = f"ERRO API ({function_name}): {message}"
                if log_callback: log_callback(msg, 'FAIL')
                return "API_ERROR"

            return data
            
        except requests.exceptions.RequestException as e:
            msg = f"ERRO de Conexão: {e}";
            if log_callback: log_callback(msg, 'FAIL')
            return "API_ERROR"
        except Exception as e:
            msg = f"Ocorreu um erro inesperado: {e}"
            if log_callback: log_callback(msg, 'FAIL')
            return "API_ERROR"
# === FIM: CLASSE CENTRAL DE API ===

# === INÍCIO: CLASSE BASE PARA ABAS ===
class BaseTab(ttk.Frame):
    def __init__(self, parent, app_instance, *args, **kwargs):
        super().__init__(parent, *args, **kwargs)
        self.app = app_instance
        self.api = self.app.api
        self.log_output = None
        self.create_widgets()

    def create_widgets(self):
        raise NotImplementedError

    def log_message(self, message, tag=None):
        if not self.log_output: return
        def append_log():
            self.log_output.config(state='normal')
            self.log_output.insert(tk.END, message + "\n", tag)
            self.log_output.see(tk.END)
            self.log_output.config(state='disabled')
        self.winfo_toplevel().after(0, append_log)

    def create_log_frame(self, parent, text="Progresso da Execução"):
        log_frame = ttk.LabelFrame(parent, text=text, style='TLabelframe')
        log_frame.pack(fill="both", expand=True, pady=(15, 0))
        self.log_output = scrolledtext.ScrolledText(log_frame, state='disabled', height=10, wrap=tk.WORD, relief='flat', font=('Consolas', 9))
        self.log_output.pack(fill="both", expand=True, padx=5, pady=5)
        self.app.stylize_widget(self.log_output, 'log_bg', 'text')
# === FIM: CLASSE BASE PARA ABAS ===

# --- ABAS DA APLICAÇÃO ---

# === INÍCIO: ABA DE CONSULTAS SIMPLES (AGORA COM BUSCA) ===
class SimpleQueryTab(BaseTab):
    def __init__(self, parent, app_instance, config, *args, **kwargs):
        self.config = config
        self.full_results = []
        super().__init__(parent, app_instance, *args, **kwargs)

    def create_widgets(self):
        main_frame = ttk.Frame(self, padding="20"); main_frame.pack(fill="both", expand=True)
        
        action_frame = ttk.Frame(main_frame); action_frame.pack(fill="x", pady=(0, 15))
        if self.config.get('input_prompt'):
            ttk.Label(action_frame, text=self.config['input_prompt']).pack(side="left", padx=(0, 10))
            self.input_var = tk.StringVar()
            self.input_entry = ttk.Entry(action_frame, textvariable=self.input_var, width=15)
            self.input_entry.pack(side="left", fill="x", expand=True)
            self.input_entry.focus()
        
        self.query_button = ttk.Button(action_frame, text=self.config['button_text'], style='Accent.TButton', command=self.start_query_thread)
        self.query_button.pack(side="right", padx=(10, 0), ipady=1 if not self.config.get('input_prompt') else 0)

        if self.config.get('search_enabled'):
            search_frame = ttk.LabelFrame(main_frame, text="Filtro Rápido")
            search_frame.pack(fill="x", pady=(0, 10))
            self.search_var = tk.StringVar()
            self.search_var.trace_add("write", self._on_search_change)
            ttk.Entry(search_frame, textvariable=self.search_var, font=('Segoe UI', 10)).pack(fill="x", padx=5, pady=5)

        self.create_log_frame(main_frame, self.config['log_title'])

    def start_query_thread(self):
        input_value = None
        if self.config.get('input_prompt'):
            input_value = self.input_var.get().strip()
            if self.config.get('input_is_mandatory', True) and not input_value: messagebox.showerror("Entrada Inválida", "Este campo não pode estar vazio."); return
            if self.config.get('input_is_numeric') and input_value and not input_value.isdigit(): messagebox.showerror("Entrada Inválida", "O valor deve ser um número."); return
            if self.config.get('input_is_numeric') and input_value: input_value = int(input_value)
        
        self.query_button.config(state='disabled')
        if hasattr(self, 'search_var'): self.search_var.set("")
        self.log_output.config(state='normal'); self.log_output.delete('1.0', tk.END); self.log_output.config(state='disabled')
        
        threading.Thread(target=self.run_query_process, args=(input_value,), daemon=True).start()

    def run_query_process(self, input_value):
        try:
            self.log_message(f">>> {self.config['start_log_msg']}...", 'INFO'); params = {}
            if self.config.get('param_key'):
                if self.config.get('param_format') == 'criteria':
                    params['criteria[0][key]'] = self.config['param_key']; params['criteria[0][value]'] = '%'
                elif input_value is not None: params[self.config['param_key']] = input_value
            
            data = self.api.call_api(self.config['ws_function'], params, self.log_message)
            
            if data == "API_ERROR": self.log_message("\nA consulta falhou.", 'FAIL')
            elif not data:
                self.log_message(f"\n{self.config['no_results_msg']}", 'WARN')
                self.full_results = []
            else:
                self.full_results = data.get('users') if 'users' in data else data
                if not self.full_results and isinstance(data, list): self.full_results = data
                self._display_results(self.full_results)
            
            self.log_message("\n>>> CONSULTA CONCLUÍDA <<<", 'SUCCESS')
        except Exception as e: self.log_message(f"\n[ERRO INESPERADO] {e}", 'FAIL')
        finally: self.winfo_toplevel().after(0, lambda: self.query_button.config(state='normal'))
    
    def _display_results(self, results):
        self.log_output.config(state='normal'); self.log_output.delete('1.0', tk.END);
        
        if not results:
            self.log_message(f"\n{self.config.get('no_results_msg', 'Nenhum resultado encontrado.')}", 'WARN')
        else:
            self.log_message(f"Exibindo {len(results)} resultado(s).", 'INFO')
            self.log_message("\n" + self.config['header_format'], 'INFO'); self.log_message("-" * 80, 'INFO')
            for item in results:
                try:
                    if 'roles' not in item or not item['roles']: item['roles'] = [{'name': 'N/A'}]
                    self.log_message(self.config['row_format'].format_map(item))
                except KeyError as e:
                     self.log_message(f"AVISO: Dado faltando no item {item.get('id', '')}: {e}", "WARN")
            self.log_message("-" * 80, 'INFO')
        self.log_output.config(state='disabled')

    def _on_search_change(self, *args):
        search_term = self.search_var.get().lower()
        if not search_term:
            filtered_results = self.full_results
        else:
            filtered_results = [
                item for item in self.full_results
                if search_term in str(item.get('fullname', '')).lower() or
                   search_term in str(item.get('shortname', '')).lower() or
                   search_term in str(item.get('email', '')).lower()
            ]
        self._display_results(filtered_results)
# === FIM: ABA DE CONSULTAS SIMPLES ===

# === INÍCIO: ABA DE CONFIGURAÇÕES ===
class ConfigTab(BaseTab):
    def create_widgets(self):
        main_frame = ttk.Frame(self, padding="20"); main_frame.pack(fill="both", expand=True)

        token_frame = ttk.LabelFrame(main_frame, text="Token de API do Moodle Web Service")
        token_frame.pack(fill="x", pady=(0, 20))
        
        ttk.Label(token_frame, text="Seu Token:").pack(side="left", padx=5, pady=8)
        self.token_var = tk.StringVar()
        token_entry = ttk.Entry(token_frame, textvariable=self.token_var, show="*")
        token_entry.pack(side="left", fill="x", expand=True, padx=5, pady=8)
        
        save_button = ttk.Button(token_frame, text="Salvar", command=self._save_token, style="TButton")
        save_button.pack(side="left", padx=5, pady=8)
        
        delete_button = ttk.Button(token_frame, text="Excluir", style="Danger.TButton", command=self._delete_token)
        delete_button.pack(side="left", padx=5, pady=8)

        theme_frame = ttk.LabelFrame(main_frame, text="Aparência")
        theme_frame.pack(fill="x", pady=(0, 10))
        
        self.dark_mode_var = tk.BooleanVar(value=(self.app.current_theme_name == 'dark'))
        theme_toggle = ttk.Checkbutton(theme_frame, text="Modo Escuro", variable=self.dark_mode_var,
                                       style='Switch.TCheckbutton', command=self._toggle_theme)
        theme_toggle.pack(anchor='w', padx=5, pady=5)

        # --- Senha de Acesso (submenu expansível) ---
        pwd_frame = ttk.LabelFrame(main_frame, text="Senha de Acesso")
        pwd_frame.pack(fill="x", pady=(10, 0))

        self.pwd_open = tk.BooleanVar(value=False)
        self.pwd_toggle_btn = ttk.Button(pwd_frame, text="Gerenciar senha ▸",
                                         command=lambda: self._toggle_pwd_panel(),
                                         style='TButton')
        self.pwd_toggle_btn.pack(anchor='w', padx=5, pady=(6, 6))

        # Painel oculto
        self.pwd_panel = ttk.Frame(pwd_frame)

        self.cur_pwd_var = tk.StringVar()
        self.new_pwd_var = tk.StringVar()
        self.new_pwd2_var = tk.StringVar()

        row = 0
        ttk.Label(self.pwd_panel, text="Senha atual:").grid(row=row, column=0, sticky="w", padx=5, pady=5)
        ttk.Entry(self.pwd_panel, textvariable=self.cur_pwd_var, show="*").grid(row=row, column=1, sticky="ew", padx=5, pady=5); row += 1
        ttk.Label(self.pwd_panel, text="Nova senha:").grid(row=row, column=0, sticky="w", padx=5, pady=5)
        ttk.Entry(self.pwd_panel, textvariable=self.new_pwd_var, show="*").grid(row=row, column=1, sticky="ew", padx=5, pady=5); row += 1
        ttk.Label(self.pwd_panel, text="Confirmar nova senha:").grid(row=row, column=0, sticky="w", padx=5, pady=5)
        ttk.Entry(self.pwd_panel, textvariable=self.new_pwd2_var, show="*").grid(row=row, column=1, sticky="ew", padx=5, pady=5); row += 1

        self.pwd_panel.columnconfigure(1, weight=1)
        ttk.Button(self.pwd_panel, text="Alterar senha", style="Accent.TButton", command=self._change_password)\
            .grid(row=row, column=0, columnspan=2, sticky="e", padx=5, pady=(10, 8))

        self.status_label = ttk.Label(main_frame, text="", anchor='center')
        self.status_label.pack(fill="x", pady=10)
        self.update_status_message()
        
    def _toggle_pwd_panel(self):
        if self.pwd_open.get():
            self.pwd_panel.pack_forget()
            self.pwd_open.set(False)
            self.pwd_toggle_btn.config(text="Gerenciar senha ▸")
        else:
            self.pwd_panel.pack(fill="x", padx=5, pady=(0, 6))
            self.pwd_open.set(True)
            self.pwd_toggle_btn.config(text="Gerenciar senha ▾")

    def _change_password(self):
        cfg = self.app.config
        cur = self.cur_pwd_var.get()
        nw = self.new_pwd_var.get()
        nw2 = self.new_pwd2_var.get()

        if not cur or not nw or not nw2:
            messagebox.showwarning("Campos obrigatórios", "Preencha todos os campos.")
            return
        if not verify_password(cfg, cur):
            messagebox.showerror("Senha atual incorreta", "A senha atual não confere.")
            return
        if nw != nw2:
            messagebox.showerror("Confirmação inválida", "A nova senha e a confirmação não conferem.")
            return
        if len(nw) < 6:
            messagebox.showwarning("Senha fraca", "Use pelo menos 6 caracteres.")
            return

        set_password_in_config(cfg, nw)
        self.app.save_config()
        self.cur_pwd_var.set(""); self.new_pwd_var.set(""); self.new_pwd2_var.set("")
        messagebox.showinfo("Sucesso", "Senha alterada com sucesso!")

    def _save_token(self):
        new_token = self.token_var.get().strip()
        if len(new_token) != 32:
            messagebox.showwarning("Token Inválido", "O token parece ter um formato inválido. Tokens do Moodle geralmente possuem 32 caracteres.")
            return
        
        self.app.config['moodle_token'] = new_token
        self.app.save_config()
        self.api.set_token(new_token)
        
        self.token_var.set("")
        self.update_status_message("Token salvo com sucesso!", "SUCCESS")
        self.app.update_tab_states(True)

    def _delete_token(self):
        if messagebox.askyesno("Confirmar Exclusão", "Você tem certeza que deseja excluir o token salvo? A ferramenta deixará de funcionar até que um novo token seja inserido."):
            self.app.config.pop('moodle_token', None)
            self.app.save_config()
            self.api.set_token(None)
            self.update_status_message("Token excluído. A ferramenta está desativada.", "WARN")
            self.app.update_tab_states(False)

    def _toggle_theme(self):
        new_theme_name = 'dark' if self.dark_mode_var.get() else 'light'
        self.app.apply_theme(new_theme_name)
        self.app.config['theme'] = new_theme_name
        self.app.save_config()

    def update_status_message(self, message="", tag=None):
        self.status_label.config(text=message)
        if tag == "SUCCESS": self.status_label.config(style="Success.TLabel")
        elif tag == "WARN": self.status_label.config(style="Warn.TLabel")
        else:
            if self.api.token:
                self.status_label.config(text="Token configurado. A ferramenta está pronta para uso.", style="Success.TLabel")
            else:
                self.status_label.config(text="Nenhum token configurado. Insira um token para começar.", style="Warn.TLabel")
# === FIM: ABA DE CONFIGURAÇÕES ===

# === INÍCIO: ABA CRIAR DISCIPLINA ===
class CreateCourseTab(BaseTab):
    def create_widgets(self):
        main_frame = ttk.Frame(self, padding="20"); main_frame.pack(fill="both", expand=True)
        fields_frame = ttk.LabelFrame(main_frame, text="Informações da Nova Disciplina")
        fields_frame.pack(fill="x", pady=(0, 10)); fields_frame.columnconfigure(1, weight=1)
        ttk.Label(fields_frame, text="Nome Completo:").grid(row=0, column=0, sticky="w", padx=5, pady=8)
        self.fullname_var = tk.StringVar()
        self.fullname_entry = ttk.Entry(fields_frame, textvariable=self.fullname_var, font=('Segoe UI', 10))
        self.fullname_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=8)
        ttk.Label(fields_frame, text="Nome Curto (Código):").grid(row=1, column=0, sticky="w", padx=5, pady=8)
        self.shortname_var = tk.StringVar()
        ttk.Entry(fields_frame, textvariable=self.shortname_var, font=('Segoe UI', 10)).grid(row=1, column=1, sticky="ew", padx=5, pady=8)
        ttk.Label(fields_frame, text="ID da Categoria:").grid(row=2, column=0, sticky="w", padx=5, pady=8)
        self.categoryid_var = tk.StringVar(value="1")
        ttk.Entry(fields_frame, textvariable=self.categoryid_var, font=('Segoe UI', 10)).grid(row=2, column=1, sticky="ew", padx=5, pady=8)
        self.create_button = ttk.Button(main_frame, text="CRIAR DISCIPLINA", style='Accent.TButton', command=self.start_creation_thread)
        self.create_button.pack(fill="x", pady=15, ipady=8); self.create_log_frame(main_frame); self.fullname_entry.focus()
    def start_creation_thread(self):
        fullname, shortname, categoryid = self.fullname_var.get().strip(), self.shortname_var.get().strip(), self.categoryid_var.get().strip()
        if not all([fullname, shortname, categoryid]): messagebox.showerror("Erro de Validação", "Todos os campos são obrigatórios!"); return
        if not categoryid.isdigit(): messagebox.showerror("Erro de Validação", "O ID da Categoria deve ser um número."); return
        self.create_button.config(state='disabled'); self.log_output.config(state='normal'); self.log_output.delete('1.0', tk.END); self.log_output.config(state='disabled')
        threading.Thread(target=self.run_creation_process, args=(fullname, shortname, int(categoryid)), daemon=True).start()
    def run_creation_process(self, fullname, shortname, categoryid):
        try:
            self.log_message(">>> INICIANDO PROCESSO DE CRIAÇÃO...", 'INFO')
            config = {"fullname": fullname, "shortname": shortname, "categoryid": categoryid, "numsections": 5}
            self.log_message("\n[PASSO 1/3] Criando a estrutura base da disciplina...", 'INFO')
            course_params = {'courses[0][' + k + ']': str(v) for k, v in config.items()}
            created_course_info = self.api.call_api('core_course_create_courses', course_params, self.log_message)
            if created_course_info == "API_ERROR" or not created_course_info or not created_course_info[0].get('id'):
                self.log_message("\n[FALHA] Não foi possível criar. Verifique se o 'Nome Curto' já existe ou se o 'ID da Categoria' está correto.", 'FAIL'); return
            new_course_id = created_course_info[0]['id']
            self.log_message(f"[SUCESSO] Disciplina criada com o ID: {new_course_id}", 'SUCCESS')
            self.log_message("\n[PASSO 2/3] Renomeando seções...", 'INFO'); nomes_secoes = ["Módulo I", "Módulo II", "Módulo III", "Módulo IV"]
            update_params = {'courses[0][id]': new_course_id}
            for i, nome in enumerate(nomes_secoes):
                update_params[f'courses[0][courseformatoptions][{i}][name]'] = f'section-{i+1}-name'; update_params[f'courses[0][courseformatoptions][{i}][value]'] = nome
            self.api.call_api('core_course_update_courses', update_params, self.log_message); self.log_message("[SUCESSO] Seções renomeadas.", 'SUCCESS')
            self.log_message("\n[PASSO 3/3] Adicionando placeholders de conteúdo (URL)...", 'INFO')
            course_contents = self.api.call_api('core_course_get_contents', {'courseid': new_course_id}, self.log_message)
            if course_contents and course_contents != "API_ERROR":
                for i, nome in enumerate(nomes_secoes):
                    section_id = course_contents[i + 1]['id']
                    self.log_message(f" - Adicionando URL no '{nome}'")
                    url_params = {'urls[0][name]': f"Conteúdo do {nome}", 'urls[0][externalurl]': f"https://www.cerrado.eadmax.net/course/view.php?id={new_course_id}", 'urls[0][course]': new_course_id, 'urls[0][section]': section_id}
                    self.api.call_api('mod_url_create_urls', url_params, self.log_message)
            self.log_message("\n>>> PROCESSO CONCLUÍDO COM SUCESSO! <<<", 'SUCCESS')
            self.log_message(f"\nLink direto para a disciplina:", 'INFO'); self.log_message(f"https://www.cerrado.eadmax.net/course/view.php?id={new_course_id}", 'LINK')
        except Exception as e: self.log_message(f"\n[ERRO INESPERADO] Ocorreu um erro: {e}", 'FAIL')
        finally: self.winfo_toplevel().after(0, lambda: self.create_button.config(state='normal'))
# === FIM: ABA CRIAR DISCIPLINA ===

# === INÍCIO: ABA DE AUDITORIA ===
class AuditTab(BaseTab):
    def create_widgets(self):
        main_frame = ttk.Frame(self, padding="20"); main_frame.pack(fill="both", expand=True)
        ttk.Label(main_frame, text="Esta ferramenta audita todos os cursos e sinaliza aqueles\ncom menos de 5 atividades do tipo 'URL'.", justify='center').pack(pady=(0, 15))
        self.audit_button = ttk.Button(main_frame, text="INICIAR AUDITORIA DE URLS", style='Accent.TButton', command=self.start_audit_thread)
        self.audit_button.pack(fill="x", pady=15, ipady=8); self.create_log_frame(main_frame, "Relatório da Auditoria")
    def start_audit_thread(self):
        self.audit_button.config(state='disabled'); self.log_output.config(state='normal'); self.log_output.delete('1.0', tk.END); self.log_output.config(state='disabled')
        threading.Thread(target=self.run_audit_process, daemon=True).start()
    def run_audit_process(self):
        try:
            self.log_message(">>> INICIANDO AUDITORIA DE URLS...", 'INFO'); url_threshold = 5
            self.log_message("Buscando a lista de todos os cursos... Isso pode levar um tempo.", 'INFO')
            all_courses = self.api.call_api('core_course_get_courses', {}, self.log_message)
            if all_courses == "API_ERROR" or not all_courses: self.log_message("Não foi possível buscar a lista de cursos.", 'FAIL'); return
            self.log_message(f"Total de {len(all_courses)} cursos encontrados. Iniciando verificação...", 'INFO'); flagged_courses = []
            for i, course in enumerate(all_courses):
                course_id, course_name = course['id'], course.get('fullname', 'Nome Indisponível')
                self.log_message(f"  Verificando ({i+1}/{len(all_courses)}): {course_name} (ID: {course_id})")
                contents = self.api.call_api('core_course_get_contents', {'courseid': course_id}, self.log_message); url_count = 0
                if contents and contents != "API_ERROR":
                    for section in contents:
                        if 'modules' in section:
                            for module in section['modules']:
                                if module.get('modname') == 'url': url_count += 1
                if url_count < url_threshold:
                    reason = f"Possui {url_count} URL(s) (abaixo do limite de {url_threshold})"; self.log_message(f"    -> ❗ Sinalizado: {reason}", 'WARN')
                    flagged_courses.append({'id': course_id, 'fullname': course_name, 'reason': reason})
            self.log_message("\n" + "="*80, 'INFO'); self.log_message("RELATÓRIO FINAL DE AUDITORIA DE URLS".center(80), 'INFO'); self.log_message("="*80, 'INFO')
            if not flagged_courses: self.log_message("\n✅ Nenhum curso atendeu aos critérios de sinalização.", 'SUCCESS')
            else:
                self.log_message(f"\nTotal de cursos sinalizados: {len(flagged_courses)}\n", 'WARN')
                self.log_message(f"{'ID':<6} | {'NOME DO CURSO':<50} | {'MOTIVO'}", 'INFO'); self.log_message("-" * 80, 'INFO')
                for item in flagged_courses: self.log_message(f"{str(item['id']):<6} | {item.get('fullname', 'N/A')[:48]:<50} | {item['reason']}", 'WARN')
            self.log_message("-" * 80, 'INFO'); self.log_message(">>> AUDITORIA CONCLUÍDA <<<", 'SUCCESS')
        except Exception as e: self.log_message(f"\n[ERRO INESPERADO] Ocorreu um erro: {e}", 'FAIL')
        finally: self.winfo_toplevel().after(0, lambda: self.audit_button.config(state='normal'))
# === FIM: ABA DE AUDITORIA ===

# === INÍCIO: ABA GERENCIAR MATRÍCULAS (MODIFICADO) ===
class ManageStudentsTab(BaseTab):
    def create_widgets(self):
        main_frame = ttk.Frame(self, padding="20"); main_frame.pack(fill="both", expand=True)
        
        user_frame = ttk.LabelFrame(main_frame, text="1. Identificar Alunos")
        user_frame.pack(fill="x", pady=(0, 10))
        ttk.Label(user_frame, text="IDs dos Alunos\n(separados por vírgula):", justify='left').pack(side="left", padx=5, pady=8)
        self.userids_var = tk.StringVar()
        self.userids_entry = ttk.Entry(user_frame, textvariable=self.userids_var, font=('Segoe UI', 10))
        self.userids_entry.pack(side="left", padx=5, pady=8, fill="x", expand=True)
        self.userids_entry.focus()
        
        action_frame = ttk.LabelFrame(main_frame, text="2. Escolher Ação"); action_frame.pack(fill="x", pady=(0, 10))
        self.action_var = tk.StringVar(value="add")
        ttk.Radiobutton(action_frame, text="Adicionar em Disciplinas", variable=self.action_var, value="add").pack(anchor='w', padx=5, pady=2)
        ttk.Radiobutton(action_frame, text="Remover de Disciplinas", variable=self.action_var, value="remove").pack(anchor='w', padx=5, pady=2)
        
        course_frame = ttk.LabelFrame(main_frame, text="3. Informar Disciplinas"); course_frame.pack(fill="x", pady=(0, 10))
        ttk.Label(course_frame, text="IDs das Disciplinas\n(separados por vírgula):", justify='left').pack(side="left", padx=5, pady=8)
        self.courseids_var = tk.StringVar()
        ttk.Entry(course_frame, textvariable=self.courseids_var, font=('Segoe UI', 10)).pack(side="left", padx=5, pady=8, fill="x", expand=True)
        
        self.execute_button = ttk.Button(main_frame, text="EXECUTAR AÇÃO", style='Accent.TButton', command=self.start_management_thread)
        self.execute_button.pack(fill="x", pady=15, ipady=8)
        self.create_log_frame(main_frame)

    def start_management_thread(self):
        user_ids_str = self.userids_var.get().strip()
        course_ids_str = self.courseids_var.get().strip()
        action = self.action_var.get()

        if not user_ids_str:
            messagebox.showerror("Erro de Validação", "Pelo menos um ID de aluno é obrigatório.")
            return
        if not course_ids_str:
            messagebox.showerror("Erro de Validação", "Pelo menos um ID de disciplina é obrigatório.")
            return

        user_ids = [int(uid.strip()) for uid in user_ids_str.split(',') if uid.strip().isdigit()]
        if not user_ids:
            messagebox.showerror("Erro de Validação", "Nenhum ID de aluno válido foi encontrado.")
            return
            
        course_ids = [int(cid.strip()) for cid in course_ids_str.split(',') if cid.strip().isdigit()]
        if not course_ids:
            messagebox.showerror("Erro de Validação", "Nenhum ID de disciplina válido foi encontrado.")
            return
            
        self.execute_button.config(state='disabled')
        self.log_output.config(state='normal'); self.log_output.delete('1.0', tk.END); self.log_output.config(state='disabled')
        
        threading.Thread(target=self.run_management_process, args=(user_ids, course_ids, action), daemon=True).start()

    def run_management_process(self, user_ids, course_ids, action):
        try:
            action_text = "Matriculando" if action == "add" else "Desmatriculando"
            self.log_message(f">>> INICIANDO PROCESSO: {action_text.upper()} {len(user_ids)} ALUNO(S) EM {len(course_ids)} DISCIPLINA(S)...", 'INFO')
            success_count, failure_count = 0, 0
            total_ops = len(user_ids) * len(course_ids)
            current_op = 0

            for user_id in user_ids:
                self.log_message(f"\n--- Processando Aluno ID: {user_id} ---", 'INFO')
                for course_id in course_ids:
                    current_op += 1
                    self.log_message(f"  ({current_op}/{total_ops}) {action_text} na disciplina ID: {course_id}...")
                    
                    if action == 'add':
                        params = {'enrolments[0][roleid]': STUDENT_ROLE_ID, 'enrolments[0][userid]': user_id, 'enrolments[0][courseid]': course_id}
                        result = self.api.call_api('enrol_manual_enrol_users', params, self.log_message, timeout=60)
                    else: # action == 'remove'
                        params = {'enrolments[0][userid]': user_id, 'enrolments[0][courseid]': course_id, 'enrolments[0][roleid]': STUDENT_ROLE_ID}
                        result = self.api.call_api('enrol_manual_unenrol_users', params, self.log_message, timeout=60)
                    
                    if result is None or result == []:
                        success_count += 1
                        self.log_message(f"    -> Sucesso! ✅", 'SUCCESS')
                    else:
                        failure_count += 1
                        self.log_message(f"    -> Falha! ❌", 'FAIL')

            self.log_message("\n--- Resumo da Operação ---", 'INFO')
            self.log_message(f"Operações bem-sucedidas: {success_count}", 'SUCCESS')
            self.log_message(f"Falhas: {failure_count}", 'FAIL' if failure_count > 0 else 'INFO')
            self.log_message(">>> PROCESSO CONCLUÍDO <<<", 'SUCCESS')
        except Exception as e:
            self.log_message(f"\n[ERRO INESPERADO] Ocorreu um erro: {e}", 'FAIL')
        finally:
            self.winfo_toplevel().after(0, lambda: self.execute_button.config(state='normal'))
# === FIM: ABA GERENCIAR MATRÍCULAS ===

# === INÍCIO: ABA DE ACESSO RÁPIDO ===
class OpenCourseTab(BaseTab):
    def create_widgets(self):
        main_frame = ttk.Frame(self, padding="20"); main_frame.pack(fill="both", expand=True)
        frame = ttk.Frame(main_frame); frame.pack(pady=20)
        ttk.Label(frame, text="ID do Curso:", font=('Segoe UI', 12)).pack(pady=5)
        self.course_id_var = tk.StringVar()
        self.course_id_entry = ttk.Entry(frame, textvariable=self.course_id_var, font=('Segoe UI', 12), width=15, justify='center')
        self.course_id_entry.pack(pady=5, ipady=4); self.course_id_entry.focus()
        self.open_button = ttk.Button(frame, text="Abrir no Navegador", style='Accent.TButton', command=self.open_course)
        self.open_button.pack(pady=20, ipady=8)
        self.status_label = ttk.Label(frame, text="", style='Accent.TLabel'); self.status_label.pack(pady=10)
        self.course_id_entry.bind('<Return>', lambda event: self.open_course()); self.open_button.bind('<Return>', lambda event: self.open_course())
    def open_course(self):
        course_id = self.course_id_var.get().strip()
        if not course_id.isdigit(): messagebox.showerror("Erro de Entrada", "Por favor, digite apenas números para o ID do curso."); return
        try:
            webbrowser.open(f"https://www.cerrado.eadmax.net/course/view.php?id={course_id}", new=2)
            self.status_label.config(text=f"Curso ID {course_id} aberto com sucesso!"); self.course_id_var.set("")
            self.winfo_toplevel().after(3000, lambda: self.status_label.config(text=""))
        except Exception as e: messagebox.showerror("Erro do Navegador", f"Não foi possível abrir o link.\nErro: {e}")
# === FIM: ABA DE ACESSO RÁPIDO ===

# === INÍCIO: CLASSE PRINCIPAL DA APLICAÇÃO ===
class MoodleToolboxApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Moodle Tools - by Matheus Araujo")
        self.root.geometry("800x650")
        
        self.config = self.load_config()
        self.current_theme_name = self.config.get('theme', 'light')
        
        self.api = MoodleAPI("https://www.cerrado.eadmax.net", self.config.get('moodle_token'))
        
        self.setup_styles()
        self.create_widgets()
        self.apply_theme(self.current_theme_name)
        
        self.update_tab_states(bool(self.api.token))

    def load_config(self):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def save_config(self):
        with open(CONFIG_FILE, 'w') as f:
            json.dump(self.config, f, indent=4)
            
    def setup_styles(self):
        self.style = ttk.Style(self.root)
        self.style.theme_use('clam')
        self.style.configure('Accent.TButton', font=('Segoe UI', 11, 'bold'), borderwidth=0, padding=10)
        self.style.configure('Danger.TButton', font=('Segoe UI', 9, 'bold'))
        self.style.configure('TNotebook.Tab', font=('Segoe UI', 10, 'bold'), padding=[10, 5])
        self.style.configure('Switch.TCheckbutton', indicatorrelief='flat', indicatormargin=-10, padding=10)

    def apply_theme(self, theme_name):
        self.current_theme_name = theme_name
        theme = THEME_DARK if theme_name == 'dark' else THEME_LIGHT
        
        bg = theme['background']; fg = theme['text']
        acc = theme['accent']; acc_active = theme['accent_active']
        light = theme['light_text']; fail = theme['fail']
        warn = theme['warn']; success = theme['success']

        self.root.configure(bg=bg)
        self.style.configure('.', background=bg, foreground=fg, font=('Segoe UI', 10))
        self.style.configure('TFrame', background=bg)
        self.style.configure('TLabel', background=bg, foreground=fg)
        self.style.configure('TLabelframe', bordercolor=theme['primary'], padding=10, background=bg)
        self.style.configure('TLabelframe.Label', background=bg, foreground=theme['primary'], font=('Segoe UI', 11))
        self.style.configure('Header.TLabel', font=('Segoe UI', 16, 'bold'), foreground=light, background=theme['secondary'])
        self.style.configure('TEntry', fieldbackground=theme['entry_bg'], foreground=fg, borderwidth=1, relief='flat')

        # Botões padrão
        self.style.configure('TButton', background=theme['secondary'], foreground=light)
        self.style.map('TButton',
            background=[('active', theme['secondary']), ('disabled', '#666666')],
            foreground=[('active', light), ('disabled', '#bbbbbb')])

        # Botão de destaque
        self.style.configure('Accent.TButton', background=acc, foreground=light)
        self.style.map('Accent.TButton',
            background=[('active', acc_active), ('disabled', '#777777')],
            foreground=[('active', light), ('disabled', '#dddddd')])

        # Botão perigoso
        self.style.configure('Danger.TButton', background=fail, foreground=light)
        self.style.map('Danger.TButton',
            background=[('active', '#c0392b'), ('disabled', '#7f8c8d')],
            foreground=[('active', light), ('disabled', '#e0e0e0')])

        # Notebook
        self.style.configure('TNotebook', background=bg, borderwidth=0)
        self.style.configure('TNotebook.Tab', background=bg, foreground=fg)
        self.style.map('TNotebook.Tab',
            background=[('selected', bg), ('active', bg)],
            foreground=[('selected', acc), ('active', acc)])

        # Check/Radiobuttons
        self.style.configure('TRadiobutton', background=bg, foreground=fg)
        self.style.map('TRadiobutton',
            foreground=[('active', acc), ('disabled', '#9e9e9e')])
        self.style.configure('TCheckbutton', background=bg, foreground=fg)
        self.style.map('TCheckbutton',
            foreground=[('active', acc), ('disabled', '#9e9e9e')])

        # Switch custom
        self.style.configure('Switch.TCheckbutton', background=bg, foreground=fg)
        self.style.map('Switch.TCheckbutton',
            foreground=[('active', acc), ('disabled', '#9e9e9e')])

        # Labels de status
        self.style.configure("Success.TLabel", foreground=success, background=bg, font=('Segoe UI', 10, 'bold'))
        self.style.configure("Warn.TLabel", foreground=warn, background=bg, font=('Segoe UI', 10, 'bold'))
        
        if hasattr(self, 'notebook'):
            self.header_frame.config(bg=theme['secondary'])
            for tab_id in self.notebook.tabs():
                tab_widget = self.root.nametowidget(tab_id)
                if hasattr(tab_widget, 'log_output') and tab_widget.log_output:
                    self.stylize_widget(tab_widget.log_output, 'log_bg', 'text')

    def stylize_widget(self, widget, bg_key, fg_key):
        theme = THEME_DARK if self.current_theme_name == 'dark' else THEME_LIGHT
        widget.config(bg=theme[bg_key], fg=theme[fg_key])
        
    def create_widgets(self):
        self.header_frame = tk.Frame(self.root)
        self.header_frame.pack(fill='x', pady=(0, 5))
        
        ttk.Label(self.header_frame, text="Moodle Tools - by Matheus Araujo", style='Header.TLabel').pack(padx=20, pady=15)
        
        notebook_frame = ttk.Frame(self.root, padding="10"); notebook_frame.pack(fill="both", expand=True)
        self.notebook = ttk.Notebook(notebook_frame)
        self.notebook.pack(fill="both", expand=True)
        
        # --- Abas ---
        create_course_tab = CreateCourseTab(self.notebook, self)
        audit_tab = AuditTab(self.notebook, self)
        manage_students_tab = ManageStudentsTab(self.notebook, self)
        
        courses_config = {'search_enabled': True, 'input_prompt': None, 'button_text': 'LISTAR DISCIPLINAS', 'log_title': 'Lista de Disciplinas', 'start_log_msg': 'Buscando todas as disciplinas...', 'no_results_msg': 'Nenhuma disciplina encontrada.', 'ws_function': 'core_course_get_courses', 'header_format': f"{'ID':<6} | {'NOME CURTO':<25} | {'NOME COMPLETO'}", 'row_format': "{id:<6} | {shortname:<25.25} | {fullname}"}
        list_courses_tab = SimpleQueryTab(self.notebook, self, courses_config)
        
        user_courses_config = {'input_prompt': 'ID do Aluno:', 'input_is_numeric': True, 'button_text': 'BUSCAR', 'log_title': 'Disciplinas do Aluno', 'start_log_msg': 'Buscando disciplinas...', 'no_results_msg': 'Nenhuma disciplina encontrada.', 'ws_function': 'core_enrol_get_users_courses', 'param_key': 'userid', 'header_format': f"{'ID CURSO':<10} | {'NOME DA DISCIPLINA'}", 'row_format': "{id:<10} | {fullname}"}
        user_courses_tab = SimpleQueryTab(self.notebook, self, user_courses_config)
        
        list_users_config = {'search_enabled': True, 'input_prompt': None, 'button_text': 'LISTAR USUÁRIOS', 'log_title': 'Lista de Usuários do Moodle', 'start_log_msg': 'Buscando todos os usuários...', 'no_results_msg': 'Nenhum usuário encontrado.', 'ws_function': 'core_user_get_users', 'param_key': 'email', 'param_format': 'criteria', 'header_format': f"{'ID':<6} | {'NOME COMPLETO':<40} | {'EMAIL'}", 'row_format': "{id:<6} | {fullname:<40} | {email}"}
        list_users_tab = SimpleQueryTab(self.notebook, self, list_users_config)
        
        list_parts_config = {'search_enabled': True, 'input_prompt': 'ID do Curso:', 'input_is_numeric': True, 'button_text': 'BUSCAR', 'log_title': 'Participantes do Curso', 'start_log_msg': 'Buscando participantes...', 'no_results_msg': 'Nenhum participante encontrado.', 'ws_function': 'core_enrol_get_enrolled_users', 'param_key': 'courseid', 'header_format': f"{'ID':<6} | {'NOME COMPLETO':<40} | {'PAPEL'}", 'row_format': "{id:<6} | {fullname:<40} | {roles[0][name]}"}
        list_participants_tab = SimpleQueryTab(self.notebook, self, list_parts_config)
        
        open_course_tab = OpenCourseTab(self.notebook, self)
        config_tab = ConfigTab(self.notebook, self)

        # --- Adicionando abas ao Notebook na ordem desejada ---
        self.notebook.add(create_course_tab, text='Criar Disciplina')
        self.notebook.add(audit_tab, text='Auditoria')
        self.notebook.add(manage_students_tab, text='Matrículas')
        self.notebook.add(list_courses_tab, text='Disciplinas')
        self.notebook.add(user_courses_tab, text='Disc. por Aluno')
        self.notebook.add(list_users_tab, text='Usuários')
        self.notebook.add(list_participants_tab, text='Participantes')
        self.notebook.add(open_course_tab, text='Acesso Rápido')
        self.notebook.add(config_tab, text='Configurações')

    def update_tab_states(self, enabled):
        state = "normal" if enabled else "disabled"
        for i, tab in enumerate(self.notebook.tabs()):
            if i < len(self.notebook.tabs()) - 1:
                self.notebook.tab(tab, state=state)

# === INÍCIO: PONTO DE ENTRADA DA APLICAÇÃO ===
if __name__ == "__main__":
    root = tk.Tk()

    # Carrega config crua para validar senha antes de abrir a UI
    tmp_cfg = {}
    try:
        with open(CONFIG_FILE, 'r') as f:
            tmp_cfg = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        tmp_cfg = {}

    # Porta de senha (padrão 774949 na primeira vez)
    if not PasswordDialog(root, tmp_cfg).run():
        root.destroy()
        raise SystemExit(0)

    # App real
    app = MoodleToolboxApp(root)
    root.mainloop()
# === FIM: PONTO DE ENTRADA DA APLICAÇÃO ===