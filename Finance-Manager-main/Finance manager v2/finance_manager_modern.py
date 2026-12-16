import customtkinter as ctk
from tkinter import messagebox
import sqlite3
import hashlib
import os
from datetime import datetime, date, timedelta
import threading
import time

try:
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False

# THEME SETTINGS
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Color palette
COLORS = {
    "bg_dark":       "#0f1117",
    "bg_card":       "#1a1d27",
    "bg_sidebar":    "#12151f",
    "bg_input":      "#1e2130",
    "accent_blue":   "#3b82f6",
    "accent_green":  "#22c55e",
    "accent_red":    "#ef4444",
    "accent_orange": "#f97316",
    "accent_purple": "#a855f7",
    "text_primary":  "#f1f5f9",
    "text_secondary":"#94a3b8",
    "text_muted":    "#475569",
    "border":        "#2a2d3e",
    "hover":         "#252838",
}

FONTS = {
    "title":   ("Segoe UI", 24, "bold"),
    "heading": ("Segoe UI", 18, "bold"),
    "subhead": ("Segoe UI", 14, "bold"),
    "body":    ("Segoe UI", 13),
    "small":   ("Segoe UI", 11),
    "tiny":    ("Segoe UI", 10),
}

CATEGORY_COLORS = {
    "Food":          "#ef4444",
    "Rent":          "#f97316",
    "Travel":        "#eab308",
    "Entertainment": "#a855f7",
    "Utilities":     "#3b82f6",
    "Healthcare":    "#22c55e",
    "Shopping":      "#ec4899",
}

# DATABASE MANAGER
class DatabaseManager:
    def __init__(self, db_path="finance_manager.db"):
        # Resolve the database beside this script so PyCharm's working directory
        # cannot accidentally create a second, empty database in another folder.
        if not os.path.isabs(db_path):
            db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), db_path)
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()
        self._init_tables()

    def _init_tables(self):
        self.cursor.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                username  VARCHAR(50) UNIQUE NOT NULL,
                password  VARCHAR(255) NOT NULL,
                email     VARCHAR(100)
            );

            CREATE TABLE IF NOT EXISTS monthly_income (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id   INTEGER NOT NULL,
                month     VARCHAR(7) NOT NULL,   -- YYYY-MM
                amount    DECIMAL(10,2) NOT NULL DEFAULT 0,
                UNIQUE(user_id, month),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS opening_balances (
                user_id INTEGER PRIMARY KEY,
                amount DECIMAL(12,2) NOT NULL DEFAULT 0,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id   INTEGER NOT NULL,
                date      DATE NOT NULL,
                type      VARCHAR(20) NOT NULL,    -- Expense | Credit | Debit
                subtype   VARCHAR(20),             -- Borrowing | Lending | Repay | Apna Paisa
                category  VARCHAR(50),
                person    VARCHAR(100),
                amount    DECIMAL(10,2) NOT NULL,
                note      TEXT,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS udhaar (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL,
                transaction_id  INTEGER,
                direction       VARCHAR(10) NOT NULL,  -- gave | took
                person          VARCHAR(100) NOT NULL,
                amount          DECIMAL(10,2) NOT NULL,
                settlement_date DATE,
                status          VARCHAR(20) DEFAULT 'Pending',  -- Pending | Cleared | Paid
                note            TEXT,
                created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id)
            );

            CREATE TABLE IF NOT EXISTS notification_tracker (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                udhaar_id   INTEGER NOT NULL,
                last_shown  DATETIME,
                dismissed   INTEGER DEFAULT 0,
                UNIQUE(user_id, udhaar_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS budgets (
                budget_id    INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id      INTEGER NOT NULL,
                month        VARCHAR(7) NOT NULL,
                category     VARCHAR(50) NOT NULL,
                limit_amount DECIMAL(10,2) NOT NULL,
                UNIQUE(user_id, month, category),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS custom_categories (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id   INTEGER NOT NULL,
                category  VARCHAR(50) NOT NULL,
                UNIQUE(user_id, category),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );
        """)
        self.conn.commit()

    def execute(self, query, params=()):
        self.cursor.execute(query, params)
        self.conn.commit()
        return self.cursor

    def fetchall(self, query, params=()):
        self.cursor.execute(query, params)
        return self.cursor.fetchall()

    def fetchone(self, query, params=()):
        self.cursor.execute(query, params)
        return self.cursor.fetchone()

    def close(self):
        self.conn.close()

    @staticmethod
    def hash_password(pw):
        return hashlib.sha256(pw.encode()).hexdigest()


# NOTIFICATION MANAGER
class NotificationManager:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def get_pending_notifications(self, user_id):
        today = date.today()
        rows = self.db.fetchall("""
            SELECT u.id, u.person, u.amount, u.direction, u.settlement_date, u.status
            FROM udhaar u
            WHERE u.user_id = ? AND u.status = 'Pending' AND u.settlement_date IS NOT NULL
            ORDER BY u.settlement_date ASC
        """, (user_id,))

        notifications = []
        for row in rows:
            sd = datetime.strptime(row["settlement_date"], "%Y-%m-%d").date()
            days_left = (sd - today).days
            direction = row["direction"]
            person = row["person"]
            amount = row["amount"]

            if days_left <= 5:
                if direction == "took":
                    msg = f"You need to repay ₹{amount:,.0f} to {person}"
                else:
                    msg = f"Collect ₹{amount:,.0f} from {person}"

                urgency = "critical" if days_left <= 1 else ("high" if days_left <= 3 else "medium")
                notifications.append({
                    "id": row["id"],
                    "message": msg,
                    "days_left": days_left,
                    "urgency": urgency,
                    "amount": amount,
                    "person": person,
                    "direction": direction,
                })
        return notifications

    def should_show(self, user_id, udhaar_id, days_left):
        row = self.db.fetchone(
            "SELECT last_shown, dismissed FROM notification_tracker WHERE user_id=? AND udhaar_id=?",
            (user_id, udhaar_id)
        )
        if not row:
            return True
        if row["dismissed"] and days_left > 1:
            return False
        if row["last_shown"]:
            last = datetime.fromisoformat(row["last_shown"])
            hours_since = (datetime.now() - last).total_seconds() / 3600
            if days_left <= 3:
                return hours_since >= 12  # twice per day
            return hours_since >= 20  # once per day
        return True

    def mark_shown(self, user_id, udhaar_id):
        self.db.execute("""
            INSERT INTO notification_tracker (user_id, udhaar_id, last_shown)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, udhaar_id) DO UPDATE SET last_shown=excluded.last_shown
        """, (user_id, udhaar_id, datetime.now().isoformat()))

    def dismiss(self, user_id, udhaar_id):
        self.db.execute("""
            INSERT INTO notification_tracker (user_id, udhaar_id, last_shown, dismissed)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(user_id, udhaar_id) DO UPDATE SET dismissed=1
        """, (user_id, udhaar_id, datetime.now().isoformat()))


# REUSABLE UI COMPONENTS
class Card(ctk.CTkFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent,
                         fg_color=COLORS["bg_card"],
                         corner_radius=16,
                         border_width=1,
                         border_color=COLORS["border"],
                         **kwargs)


class StatCard(ctk.CTkFrame):
    def __init__(self, parent, title, value, icon, color, **kwargs):
        super().__init__(parent,
                         fg_color=COLORS["bg_card"],
                         corner_radius=16,
                         border_width=1,
                         border_color=COLORS["border"],
                         **kwargs)
        self.configure(cursor="hand2")

        icon_lbl = ctk.CTkLabel(self, text=icon, font=("Segoe UI", 28),
                                 text_color=color)
        icon_lbl.pack(anchor="w", padx=20, pady=(18, 4))

        title_lbl = ctk.CTkLabel(self, text=title, font=FONTS["small"],
                                  text_color=COLORS["text_secondary"])
        title_lbl.pack(anchor="w", padx=20)

        val_lbl = ctk.CTkLabel(self, text=value, font=FONTS["heading"],
                                text_color=COLORS["text_primary"])
        val_lbl.pack(anchor="w", padx=20, pady=(4, 18))

        # Hover effect
        for w in (self, icon_lbl, title_lbl, val_lbl):
            w.bind("<Enter>", lambda e: self.configure(fg_color=COLORS["hover"]))
            w.bind("<Leave>", lambda e: self.configure(fg_color=COLORS["bg_card"]))

        self._val_lbl = val_lbl

    def update_value(self, value):
        self._val_lbl.configure(text=value)


class ModernButton(ctk.CTkButton):
    def __init__(self, parent, text, command=None, style="primary", **kwargs):
        colors = {
            "primary": (COLORS["accent_blue"],   "#2563eb"),
            "success": (COLORS["accent_green"],  "#16a34a"),
            "danger":  (COLORS["accent_red"],    "#dc2626"),
            "ghost":   (COLORS["bg_input"],      COLORS["hover"]),
        }
        fg, hover = colors.get(style, colors["primary"])
        # Allow individual buttons to override the default height without
        # passing height twice to CustomTkinter.
        button_height = kwargs.pop("height", 40)
        super().__init__(parent,
                         text=text,
                         command=command,
                         fg_color=fg,
                         hover_color=hover,
                         corner_radius=10,
                         height=button_height,
                         font=FONTS["body"],
                         **kwargs)


class ModernEntry(ctk.CTkEntry):
    def __init__(self, parent, placeholder="", **kwargs):
        super().__init__(parent,
                         placeholder_text=placeholder,
                         fg_color=COLORS["bg_input"],
                         border_color=COLORS["border"],
                         border_width=1,
                         corner_radius=10,
                         height=42,
                         font=FONTS["body"],
                         text_color=COLORS["text_primary"],
                         placeholder_text_color=COLORS["text_muted"],
                         **kwargs)


class ModernDropdown(ctk.CTkOptionMenu):
    def __init__(self, parent, values, variable=None, command=None, **kwargs):
        super().__init__(parent,
                         values=values,
                         variable=variable,
                         command=command,
                         fg_color=COLORS["bg_input"],
                         button_color=COLORS["accent_blue"],
                         button_hover_color="#2563eb",
                         dropdown_fg_color=COLORS["bg_card"],
                         dropdown_hover_color=COLORS["hover"],
                         corner_radius=10,
                         height=42,
                         font=FONTS["body"],
                         text_color=COLORS["text_primary"],
                         **kwargs)


class SectionLabel(ctk.CTkLabel):
    def __init__(self, parent, text, **kwargs):
        super().__init__(parent, text=text, font=FONTS["subhead"],
                         text_color=COLORS["text_secondary"], **kwargs)


# DATE PICKER DIALOG
class DatePickerDialog(ctk.CTkToplevel):
    def __init__(self, parent, title="Select Date", initial_date=None):
        super().__init__(parent)
        self.title(title)
        self.geometry("320x360")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_card"])
        self.grab_set()
        self.result = None

        if initial_date:
            self._current = initial_date
        else:
            self._current = date.today()

        self._build()
        self.wait_window()

    def _build(self):
        # Header with month/year nav
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(16, 8))

        ctk.CTkButton(hdr, text="◀", width=36, height=36,
                       fg_color=COLORS["bg_input"], hover_color=COLORS["hover"],
                       command=self._prev_month).pack(side="left")

        self._month_lbl = ctk.CTkLabel(hdr, text="", font=FONTS["subhead"],
                                        text_color=COLORS["text_primary"])
        self._month_lbl.pack(side="left", expand=True)

        ctk.CTkButton(hdr, text="▶", width=36, height=36,
                       fg_color=COLORS["bg_input"], hover_color=COLORS["hover"],
                       command=self._next_month).pack(side="right")

        # Days header
        days_hdr = ctk.CTkFrame(self, fg_color="transparent")
        days_hdr.pack(fill="x", padx=16)
        for d in ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]:
            ctk.CTkLabel(days_hdr, text=d, width=36, font=FONTS["tiny"],
                          text_color=COLORS["text_secondary"]).pack(side="left")

        # Calendar grid
        self._cal_frame = ctk.CTkFrame(self, fg_color="transparent")
        self._cal_frame.pack(fill="both", expand=True, padx=16, pady=8)

        # Buttons
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 16))
        ModernButton(btn_row, "Today", command=self._go_today, style="ghost").pack(side="left")
        ModernButton(btn_row, "OK", command=self._ok).pack(side="right")

        self._render_calendar()

    def _render_calendar(self):
        for w in self._cal_frame.winfo_children():
            w.destroy()

        self._month_lbl.configure(text=self._current.strftime("%B %Y"))
        first = self._current.replace(day=1)
        start_wd = first.weekday()  # 0=Monday
        import calendar
        _, num_days = calendar.monthrange(self._current.year, self._current.month)

        row_frame = None
        col = 0

        # Empty cells
        if start_wd > 0:
            row_frame = ctk.CTkFrame(self._cal_frame, fg_color="transparent")
            row_frame.pack(fill="x", pady=1)
            for _ in range(start_wd):
                ctk.CTkLabel(row_frame, text="", width=36).pack(side="left")
            col = start_wd

        for day_num in range(1, num_days + 1):
            if col == 0 or col == 7:
                row_frame = ctk.CTkFrame(self._cal_frame, fg_color="transparent")
                row_frame.pack(fill="x", pady=1)
                col = 0

            d = date(self._current.year, self._current.month, day_num)
            is_selected = (d == self._current)
            is_today = (d == date.today())

            fg = COLORS["accent_blue"] if is_selected else (COLORS["bg_input"] if is_today else "transparent")
            tc = COLORS["text_primary"] if (is_selected or is_today) else COLORS["text_secondary"]

            btn = ctk.CTkButton(row_frame, text=str(day_num), width=36, height=32,
                                  fg_color=fg, hover_color=COLORS["hover"],
                                  corner_radius=8, font=FONTS["tiny"], text_color=tc,
                                  command=lambda d=d: self._select(d))
            btn.pack(side="left", padx=1)
            col += 1

    def _select(self, d):
        self._current = d
        self._render_calendar()

    def _prev_month(self):
        m = self._current.month - 1
        y = self._current.year
        if m == 0:
            m, y = 12, y - 1
        self._current = self._current.replace(year=y, month=m, day=1)
        self._render_calendar()

    def _next_month(self):
        m = self._current.month + 1
        y = self._current.year
        if m == 13:
            m, y = 1, y + 1
        self._current = self._current.replace(year=y, month=m, day=1)
        self._render_calendar()

    def _go_today(self):
        self._current = date.today()
        self._render_calendar()

    def _ok(self):
        self.result = self._current
        self.destroy()


# MAIN APPLICATION
class FinanceApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("💰 Personal Finance Manager")
        self.geometry("1300x800")
        self.minsize(1100, 700)
        self.configure(fg_color=COLORS["bg_dark"])

        self.db = DatabaseManager()
        self.notif_mgr = NotificationManager(self.db)

        self.current_user_id = None
        self.current_username = None
        self.sidebar_visible = False
        self.time_filter = ctk.StringVar(value="Monthly")

        self.default_categories = ["Food", "Rent", "Travel", "Entertainment",
                                    "Utilities", "Healthcare", "Shopping"]

        self._show_login()

    # ── AUTH SCREENS ──

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()

    def _show_login(self):
        self._clear()

        outer = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"])
        outer.pack(expand=True, fill="both")

        card = Card(outer, width=420, height=500)
        card.place(relx=0.5, rely=0.5, anchor="center")
        card.pack_propagate(False)

        # Logo
        ctk.CTkLabel(card, text="💰", font=("Segoe UI", 48)).pack(pady=(32, 4))
        ctk.CTkLabel(card, text="Finance Manager", font=FONTS["title"],
                      text_color=COLORS["text_primary"]).pack()
        ctk.CTkLabel(card, text="Sign in to your account", font=FONTS["small"],
                      text_color=COLORS["text_secondary"]).pack(pady=(4, 24))

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=32)

        SectionLabel(form, "Username").pack(anchor="w", pady=(0, 4))
        self._login_user = ModernEntry(form, placeholder="Enter username")
        self._login_user.pack(fill="x", pady=(0, 12))

        SectionLabel(form, "Password").pack(anchor="w", pady=(0, 4))
        self._login_pw = ModernEntry(form, placeholder="Enter password", show="•")
        self._login_pw.pack(fill="x", pady=(0, 20))

        ModernButton(form, "Sign In", command=self._login, style="primary").pack(fill="x")
        ctk.CTkLabel(form, text="or", font=FONTS["small"],
                      text_color=COLORS["text_muted"]).pack(pady=8)
        ModernButton(form, "Create Account", command=self._show_signup, style="ghost").pack(fill="x")

        self.bind("<Return>", lambda e: self._login())

    def _show_signup(self):
        self._clear()

        outer = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"])
        outer.pack(expand=True, fill="both")

        card = Card(outer, width=440, height=560)
        card.place(relx=0.5, rely=0.5, anchor="center")
        card.pack_propagate(False)

        ctk.CTkLabel(card, text="Create Account", font=FONTS["title"],
                      text_color=COLORS["text_primary"]).pack(pady=(32, 4))
        ctk.CTkLabel(card, text="Join Finance Manager today", font=FONTS["small"],
                      text_color=COLORS["text_secondary"]).pack(pady=(0, 24))

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=32)

        fields = [
            ("Username *", "Choose a username", False),
            ("Email (optional)", "your@email.com", False),
            ("Password *", "Create a strong password", True),
            ("Confirm Password *", "Repeat your password", True),
        ]
        self._signup_entries = []
        for lbl, ph, hide in fields:
            SectionLabel(form, lbl).pack(anchor="w", pady=(0, 4))
            e = ModernEntry(form, placeholder=ph, show="•" if hide else "")
            e.pack(fill="x", pady=(0, 12))
            self._signup_entries.append(e)

        ModernButton(form, "Create Account", command=self._signup, style="success").pack(fill="x", pady=(8, 4))
        ModernButton(form, "← Back to Login", command=self._show_login, style="ghost").pack(fill="x")

    def _login(self):
        username = self._login_user.get().strip()
        password = self._login_pw.get()
        if not username or not password:
            messagebox.showerror("Error", "Please fill in all fields")
            return
        row = self.db.fetchone(
            "SELECT user_id, username FROM users WHERE username=? AND password=?",
            (username, self.db.hash_password(password))
        )
        if row:
            self.current_user_id = row["user_id"]
            self.current_username = row["username"]
            self._build_main_ui()
            self._show_dashboard()
            self._check_notifications()
        else:
            messagebox.showerror("Login Failed", "Invalid username or password")

    def _signup(self):
        uname = self._signup_entries[0].get().strip()
        email = self._signup_entries[1].get().strip()
        pw    = self._signup_entries[2].get()
        cpw   = self._signup_entries[3].get()
        if not uname or not pw:
            messagebox.showerror("Error", "Username and Password are required")
            return
        if pw != cpw:
            messagebox.showerror("Error", "Passwords do not match")
            return
        if len(pw) < 6:
            messagebox.showerror("Error", "Password must be at least 6 characters")
            return
        try:
            self.db.execute(
                "INSERT INTO users (username, password, email) VALUES (?, ?, ?)",
                (uname, self.db.hash_password(pw), email or None)
            )
            messagebox.showinfo("Success", "Account created! Please log in.")
            self._show_login()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Username already exists")

    # ── MAIN UI SHELL ───

    def _build_main_ui(self):
        self._clear()
        self.unbind("<Return>")

        # Topbar
        self._topbar = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], height=60,
                                     corner_radius=0)
        self._topbar.pack(fill="x", side="top")
        self._topbar.pack_propagate(False)

        # Hamburger
        ctk.CTkButton(self._topbar, text="☰", width=48, height=48,
                       fg_color="transparent", hover_color=COLORS["hover"],
                       font=("Segoe UI", 20), command=self._toggle_sidebar
                       ).pack(side="left", padx=8)

        ctk.CTkLabel(self._topbar, text="💰 Finance Manager", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(side="left", padx=4)

        # Time filter
        filter_frame = ctk.CTkFrame(self._topbar, fg_color="transparent")
        filter_frame.pack(side="right", padx=16)
        for f in ["Today", "Weekly", "Monthly", "Annually"]:
            ctk.CTkButton(filter_frame, text=f, width=72, height=32,
                           fg_color=COLORS["accent_blue"] if f == "Monthly" else COLORS["bg_input"],
                           hover_color=COLORS["hover"],
                           font=FONTS["tiny"], corner_radius=8,
                           command=lambda x=f: self._set_filter(x)
                           ).pack(side="left", padx=2)

        # Body
        body = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"], corner_radius=0)
        body.pack(fill="both", expand=True)

        # Sidebar (hidden by default)
        self._sidebar = ctk.CTkFrame(body, fg_color=COLORS["bg_sidebar"],
                                      width=240, corner_radius=0)
        # NOT packed initially

        # Content area
        self._content = ctk.CTkFrame(body, fg_color=COLORS["bg_dark"], corner_radius=0)
        self._content.pack(fill="both", expand=True)

        self._body = body

    def _toggle_sidebar(self):
        if self.sidebar_visible:
            self._sidebar.pack_forget()
            self.sidebar_visible = False
        else:
            self._sidebar.pack(side="left", fill="y", before=self._content)
            self._build_sidebar()
            self.sidebar_visible = True

    def _build_sidebar(self):
        for w in self._sidebar.winfo_children():
            w.destroy()

        # User info
        info = ctk.CTkFrame(self._sidebar, fg_color=COLORS["bg_card"], corner_radius=12)
        info.pack(fill="x", padx=12, pady=(16, 8))
        ctk.CTkLabel(info, text="👤", font=("Segoe UI", 28)).pack(pady=(12, 4))
        ctk.CTkLabel(info, text=self.current_username, font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack()
        ctk.CTkLabel(info, text="Personal Account", font=FONTS["tiny"],
                      text_color=COLORS["text_secondary"]).pack(pady=(2, 12))

        items = [
            ("🏠  Dashboard",        self._show_dashboard),
            ("➕  Add Transaction",   self._show_add_transaction),
            ("📋  Transactions",      self._show_transactions),
            ("📊  Reports",           self._show_reports),
            ("💼  Budget",            self._show_budget),
            ("🤝  Udhaar",            self._show_udhaar),
            ("👤  Profile",           self._show_profile),
        ]
        for label, cmd in items:
            btn = ctk.CTkButton(self._sidebar, text=label, anchor="w",
                                 fg_color="transparent", hover_color=COLORS["hover"],
                                 font=FONTS["body"], text_color=COLORS["text_primary"],
                                 height=44, corner_radius=10,
                                 command=lambda c=cmd: (self._toggle_sidebar(), c()))
            btn.pack(fill="x", padx=12, pady=2)

        ctk.CTkFrame(self._sidebar, fg_color=COLORS["border"], height=1).pack(
            fill="x", padx=12, pady=12)

        ctk.CTkButton(self._sidebar, text="🚪  Logout", anchor="w",
                       fg_color="transparent", hover_color=COLORS["accent_red"],
                       font=FONTS["body"], text_color=COLORS["accent_red"],
                       height=44, corner_radius=10,
                       command=self._logout).pack(fill="x", padx=12, pady=(0, 16))

    def _set_filter(self, f):
        self.time_filter.set(f)
        # Rebuild topbar filters
        for w in self._topbar.winfo_children():
            if isinstance(w, ctk.CTkFrame):
                for btn in w.winfo_children():
                    if isinstance(btn, ctk.CTkButton):
                        fg = COLORS["accent_blue"] if btn.cget("text") == f else COLORS["bg_input"]
                        btn.configure(fg_color=fg)
        # Refresh current view if dashboard/reports
        self._refresh_current_view()

    def _refresh_current_view(self):
        pass  # Will be set by show_dashboard etc.

    def _clear_content(self):
        for w in self._content.winfo_children():
            w.destroy()

    def _content_scroll(self):
        """Return a scrollable frame inside content"""
        self._clear_content()
        outer = ctk.CTkScrollableFrame(self._content, fg_color=COLORS["bg_dark"],
                                        scrollbar_button_color=COLORS["border"])
        outer.pack(fill="both", expand=True, padx=0)
        return outer

    # ── NOTIFICATIONS ──

    def _check_notifications(self):
        notifs = self.notif_mgr.get_pending_notifications(self.current_user_id)
        to_show = [n for n in notifs
                   if self.notif_mgr.should_show(self.current_user_id, n["id"], n["days_left"])]
        if to_show:
            self._show_notifications_popup(to_show)

    def _show_notifications_popup(self, notifs):
        dlg = ctk.CTkToplevel(self)
        dlg.title("🔔 Notifications")
        dlg.geometry("420x500")
        dlg.configure(fg_color=COLORS["bg_card"])
        dlg.grab_set()

        ctk.CTkLabel(dlg, text="🔔 Reminders", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(pady=(20, 8), padx=20, anchor="w")

        scroll = ctk.CTkScrollableFrame(dlg, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=12, pady=8)

        for n in notifs:
            urg_color = {"critical": COLORS["accent_red"],
                         "high": COLORS["accent_orange"],
                         "medium": COLORS["accent_blue"]}[n["urgency"]]

            card = ctk.CTkFrame(scroll, fg_color=COLORS["bg_input"], corner_radius=12)
            card.pack(fill="x", pady=4)

            ctk.CTkLabel(card, text=n["message"], font=FONTS["body"],
                          text_color=COLORS["text_primary"], wraplength=340,
                          justify="left").pack(anchor="w", padx=16, pady=(12, 4))

            days = n["days_left"]
            day_text = "Today!" if days <= 0 else f"{days} day{'s' if days > 1 else ''} left"
            ctk.CTkLabel(card, text=day_text, font=FONTS["small"],
                          text_color=urg_color).pack(anchor="w", padx=16, pady=(0, 12))

            self.notif_mgr.mark_shown(self.current_user_id, n["id"])

        if any(n["days_left"] > 1 for n in notifs):
            ModernButton(dlg, "Dismiss", command=dlg.destroy, style="ghost").pack(pady=12)
        else:
            ctk.CTkLabel(dlg, text="⚠️ Due today — cannot dismiss",
                          font=FONTS["small"], text_color=COLORS["accent_red"]).pack(pady=4)
            ModernButton(dlg, "OK", command=dlg.destroy, style="danger").pack(pady=8)

    # ── DASHBOARD ──

    def _show_dashboard(self):
        self._refresh_current_view = self._show_dashboard
        scroll = self._content_scroll()
        pad = {"padx": 24, "pady": 8}

        # Welcome
        welcome = ctk.CTkFrame(scroll, fg_color="transparent")
        welcome.pack(fill="x", **pad)
        ctk.CTkLabel(welcome, text=f"Welcome back, {self.current_username} 👋",
                      font=FONTS["title"], text_color=COLORS["text_primary"]).pack(side="left")
        ctk.CTkLabel(welcome, text=datetime.now().strftime("%A, %d %B %Y"),
                      font=FONTS["body"], text_color=COLORS["text_secondary"]).pack(side="right")

        # Summary
        balance, income, expenses, savings = self._get_summary()

        cards_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        cards_frame.pack(fill="x", padx=24, pady=8)
        cards_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        stats = [
            ("Balance",   f"₹{balance:,.0f}",  "💳", COLORS["accent_blue"]),
            ("Income",    f"₹{income:,.0f}",   "📈", COLORS["accent_green"]),
            ("Expenses",  f"₹{expenses:,.0f}", "📉", COLORS["accent_red"]),
            ("Savings",   f"₹{savings:,.0f}",  "🏦", COLORS["accent_purple"]),
        ]
        for i, (t, v, ic, c) in enumerate(stats):
            card = StatCard(cards_frame, t, v, ic, c)
            card.grid(row=0, column=i, padx=6, pady=6, sticky="nsew")

        balance_tools = ctk.CTkFrame(scroll, fg_color="transparent")
        balance_tools.pack(fill="x", padx=30, pady=(0, 8))
        ctk.CTkLabel(balance_tools,
                     text="Balance is calculated from your opening balance and all recorded transactions.",
                     font=FONTS["tiny"], text_color=COLORS["text_muted"]).pack(side="left")
        ModernButton(balance_tools, "✎ Set Opening Balance", command=self._set_opening_balance,
                     style="ghost", width=170, height=30).pack(side="right")

        # Charts row
        if MATPLOTLIB_AVAILABLE:
            charts_row = ctk.CTkFrame(scroll, fg_color="transparent")
            charts_row.pack(fill="x", padx=24, pady=8)
            charts_row.grid_columnconfigure((0, 1), weight=1)

            # Bar chart
            bar_card = Card(charts_row)
            bar_card.grid(row=0, column=0, padx=6, sticky="nsew")
            ctk.CTkLabel(bar_card, text="Category Expenses", font=FONTS["subhead"],
                          text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 8))
            self._render_bar_chart(bar_card)

            # Pie chart
            pie_card = Card(charts_row)
            pie_card.grid(row=0, column=1, padx=6, sticky="nsew")
            ctk.CTkLabel(pie_card, text="Spending Breakdown", font=FONTS["subhead"],
                          text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 8))
            self._render_pie_chart(pie_card, income, expenses)
        else:
            no_chart = Card(scroll)
            no_chart.pack(fill="x", padx=24, pady=8)
            ctk.CTkLabel(no_chart, text="📊 Install matplotlib for charts: pip install matplotlib",
                          font=FONTS["body"], text_color=COLORS["text_secondary"]).pack(pady=24)

        # Recent transactions
        rec_card = Card(scroll)
        rec_card.pack(fill="x", padx=24, pady=8)
        ctk.CTkLabel(rec_card, text="Recent Transactions", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 4))
        self._render_recent_transactions(rec_card)

        # Pending Udhaar
        udhaar_card = Card(scroll)
        udhaar_card.pack(fill="x", padx=24, pady=(8, 24))
        ctk.CTkLabel(udhaar_card, text="Pending Udhaar", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 4))
        self._render_pending_udhaar(udhaar_card)

    def _get_date_filter(self):
        f = self.time_filter.get()
        today = date.today()
        if f == "Today":
            return today.isoformat(), today.isoformat()
        elif f == "Weekly":
            start = today - timedelta(days=today.weekday())
            return start.isoformat(), today.isoformat()
        elif f == "Monthly":
            start = today.replace(day=1)
            return start.isoformat(), today.isoformat()
        else:  # Annually
            start = today.replace(month=1, day=1)
            return start.isoformat(), today.isoformat()

    def _get_summary(self):
        """Return current cash balance and selected-period income/expense totals.

        Credit/Apna Paisa is counted as income. Borrowing increases cash but is
        not treated as earned income. Debit transactions (repayment/lending)
        reduce cash, while Expense transactions reduce both cash and savings.
        """
        start, end = self._get_date_filter()

        row = self.db.fetchone("""
            SELECT COALESCE(SUM(CASE WHEN type='Credit' AND COALESCE(subtype,'') <> 'Borrowing'
                                     THEN amount ELSE 0 END), 0) AS income,
                   COALESCE(SUM(CASE WHEN type='Expense' THEN amount ELSE 0 END), 0) AS expenses
            FROM transactions
            WHERE user_id=? AND date BETWEEN ? AND ?
        """, (self.current_user_id, start, end))
        income = float(row["income"] or 0)
        expenses = float(row["expenses"] or 0)
        savings = income - expenses

        opening = self.db.fetchone(
            "SELECT amount FROM opening_balances WHERE user_id=?", (self.current_user_id,)
        )
        opening_balance = float(opening["amount"] or 0) if opening else 0.0
        cash = self.db.fetchone("""
            SELECT COALESCE(SUM(CASE
                WHEN type='Credit' THEN amount
                WHEN type IN ('Debit','Expense') THEN -amount
                ELSE 0 END), 0) AS movement
            FROM transactions WHERE user_id=?
        """, (self.current_user_id,))
        balance = opening_balance + float(cash["movement"] or 0)
        return balance, income, expenses, savings

    def _set_opening_balance(self):
        row = self.db.fetchone(
            "SELECT amount FROM opening_balances WHERE user_id=?", (self.current_user_id,)
        )
        current = float(row["amount"] or 0) if row else 0.0
        dlg = ctk.CTkToplevel(self)
        dlg.title("Set Opening Balance")
        dlg.geometry("420x240")
        dlg.resizable(False, False)
        dlg.configure(fg_color=COLORS["bg_card"])
        dlg.transient(self)
        dlg.grab_set()
        ctk.CTkLabel(dlg, text="Opening Balance", font=FONTS["heading"],
                     text_color=COLORS["text_primary"]).pack(anchor="w", padx=24, pady=(24, 6))
        ctk.CTkLabel(dlg, text="Enter the amount you had before recording transactions.",
                     font=FONTS["small"], text_color=COLORS["text_secondary"],
                     wraplength=360).pack(anchor="w", padx=24, pady=(0, 12))
        entry = ModernEntry(dlg, placeholder="0.00")
        entry.pack(fill="x", padx=24, pady=4)
        entry.insert(0, f"{current:.2f}")

        def save():
            try:
                amount = float(entry.get().strip())
                if amount < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Invalid amount", "Enter a valid balance of 0 or more.", parent=dlg)
                return
            self.db.execute("""
                INSERT INTO opening_balances (user_id, amount, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id) DO UPDATE SET amount=excluded.amount,
                    updated_at=CURRENT_TIMESTAMP
            """, (self.current_user_id, amount))
            dlg.destroy()
            self._show_dashboard()

        ModernButton(dlg, "Save Opening Balance", command=save, style="success").pack(
            anchor="e", padx=24, pady=16)

    def _get_category_expenses(self):
        start, end = self._get_date_filter()
        rows = self.db.fetchall("""
            SELECT category, SUM(amount) as total
            FROM transactions
            WHERE user_id=? AND type='Expense' AND date BETWEEN ? AND ?
            GROUP BY category ORDER BY total DESC
        """, (self.current_user_id, start, end))
        return [(r["category"], r["total"]) for r in rows]

    def _render_bar_chart(self, parent):
        data = self._get_category_expenses()
        if not data:
            ctk.CTkLabel(parent, text="No expense data", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=24)
            return

        cats, vals = zip(*data)
        max_v = max(vals)
        colors = [CATEGORY_COLORS.get(c, "#64748b") for c in cats]

        fig, ax = plt.subplots(figsize=(5, 3.2))
        fig.patch.set_facecolor("#1a1d27")
        ax.set_facecolor("#1a1d27")

        bars = ax.bar(cats, vals, color=colors, width=0.6, zorder=3)
        # Highlight highest
        bars[0].set_linewidth(2)
        bars[0].set_edgecolor("white")

        ax.set_xlabel("", color=COLORS["text_secondary"])
        ax.set_ylabel("Amount (₹)", color=COLORS["text_secondary"], fontsize=9)
        ax.tick_params(colors=COLORS["text_secondary"], labelsize=8)
        ax.spines[:].set_color(COLORS["border"])
        ax.yaxis.grid(True, color=COLORS["border"], linestyle="--", alpha=0.5)
        ax.set_xticklabels(cats, rotation=20, ha="right")
        plt.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=(0, 12))
        plt.close(fig)

    def _render_pie_chart(self, parent, income, expenses):
        data = self._get_category_expenses()
        remaining = income - expenses
        if not data and remaining <= 0:
            ctk.CTkLabel(parent, text="No data", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=24)
            return

        labels, sizes, colors = [], [], []
        for cat, val in data:
            labels.append(cat)
            sizes.append(val)
            colors.append(CATEGORY_COLORS.get(cat, "#64748b"))

        if remaining > 0:
            labels.append("Remaining")
            sizes.append(remaining)
            colors.append(COLORS["accent_green"])

        fig, ax = plt.subplots(figsize=(4.5, 3.2))
        fig.patch.set_facecolor("#1a1d27")
        ax.set_facecolor("#1a1d27")

        wedges, _ = ax.pie(sizes, colors=colors, startangle=90,
                            wedgeprops={"linewidth": 2, "edgecolor": "#1a1d27"})

        patches = [mpatches.Patch(color=c, label=l) for c, l in zip(colors, labels)]
        ax.legend(handles=patches, loc="lower center", fontsize=7,
                   facecolor="#1a1d27", labelcolor=COLORS["text_secondary"],
                   ncol=2, bbox_to_anchor=(0.5, -0.15))
        plt.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=(0, 12))
        plt.close(fig)

    def _render_recent_transactions(self, parent):
        rows = self.db.fetchall("""
            SELECT date, type, category, person, amount, note, subtype
            FROM transactions WHERE user_id=?
            ORDER BY date DESC, transaction_id DESC LIMIT 8
        """, (self.current_user_id,))

        if not rows:
            ctk.CTkLabel(parent, text="No transactions yet", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=16)
            return

        for r in rows:
            row_f = ctk.CTkFrame(parent, fg_color="transparent")
            row_f.pack(fill="x", padx=16, pady=3)

            icon = "🍽️" if r["type"] == "Expense" else ("📥" if r["type"] == "Credit" else "📤")
            label = r["category"] or r["person"] or r["subtype"] or r["type"]
            color = (COLORS["accent_red"] if r["type"] == "Expense"
                     else COLORS["accent_green"] if r["type"] == "Credit"
                     else COLORS["accent_orange"])
            sign = "-" if r["type"] == "Expense" else "+"

            ctk.CTkLabel(row_f, text=f"{icon}  {label}", font=FONTS["body"],
                          text_color=COLORS["text_primary"]).pack(side="left")
            ctk.CTkLabel(row_f, text=r["date"], font=FONTS["tiny"],
                          text_color=COLORS["text_muted"]).pack(side="left", padx=12)
            ctk.CTkLabel(row_f, text=f"{sign}₹{r['amount']:,.0f}", font=FONTS["subhead"],
                          text_color=color).pack(side="right")

        ctk.CTkFrame(parent, fg_color=COLORS["border"], height=1).pack(
            fill="x", padx=16, pady=4)

    def _render_pending_udhaar(self, parent):
        rows = self.db.fetchall("""
            SELECT person, direction, amount, settlement_date, status
            FROM udhaar WHERE user_id=? AND status='Pending'
            ORDER BY settlement_date ASC LIMIT 5
        """, (self.current_user_id,))

        if not rows:
            ctk.CTkLabel(parent, text="No pending Udhaar 🎉", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=16)
            return

        for r in rows:
            row_f = ctk.CTkFrame(parent, fg_color="transparent")
            row_f.pack(fill="x", padx=16, pady=3)

            icon = "📤" if r["direction"] == "gave" else "📥"
            label = f"{icon}  {r['person']} — {'Lent' if r['direction'] == 'gave' else 'Borrowed'}"
            ctk.CTkLabel(row_f, text=label, font=FONTS["body"],
                          text_color=COLORS["text_primary"]).pack(side="left")
            ctk.CTkLabel(row_f, text=f"₹{r['amount']:,.0f}", font=FONTS["subhead"],
                          text_color=COLORS["accent_orange"]).pack(side="right")
            if r["settlement_date"]:
                ctk.CTkLabel(row_f, text=f"Due: {r['settlement_date']}",
                              font=FONTS["tiny"], text_color=COLORS["text_muted"]).pack(side="right", padx=12)

        ctk.CTkFrame(parent, fg_color=COLORS["border"], height=1).pack(
            fill="x", padx=16, pady=4)

    # ── ADD TRANSACTION ──

    def _show_add_transaction(self):
        self._clear_content()

        scroll = ctk.CTkScrollableFrame(self._content, fg_color=COLORS["bg_dark"])
        scroll.pack(fill="both", expand=True, padx=24, pady=16)

        ctk.CTkLabel(scroll, text="Add Transaction", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", pady=(0, 16))

        card = Card(scroll)
        card.pack(fill="x", pady=4)

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=24, pady=20)

        # Date
        SectionLabel(form, "Date").pack(anchor="w", pady=(0, 4))
        date_row = ctk.CTkFrame(form, fg_color="transparent")
        date_row.pack(fill="x", pady=(0, 12))
        self._txn_date_var = ctk.StringVar(value=date.today().isoformat())
        self._txn_date_lbl = ctk.CTkLabel(date_row, textvariable=self._txn_date_var,
                                           font=FONTS["body"], text_color=COLORS["text_primary"],
                                           fg_color=COLORS["bg_input"], corner_radius=10,
                                           width=180, height=42)
        self._txn_date_lbl.pack(side="left")
        ModernButton(date_row, "📅 Pick Date",
                      command=self._pick_txn_date, style="ghost").pack(side="left", padx=8)

        # Type
        SectionLabel(form, "Transaction Type").pack(anchor="w", pady=(0, 4))
        self._txn_type_var = ctk.StringVar(value="Expense")
        type_row = ctk.CTkFrame(form, fg_color="transparent")
        type_row.pack(fill="x", pady=(0, 16))
        for t in ["Expense", "Credit", "Debit"]:
            colors_map = {"Expense": COLORS["accent_red"],
                           "Credit":  COLORS["accent_green"],
                           "Debit":   COLORS["accent_orange"]}
            btn = ctk.CTkButton(type_row, text=t, width=110, height=40,
                                  fg_color=COLORS["bg_input"], hover_color=colors_map[t],
                                  corner_radius=10, font=FONTS["body"],
                                  command=lambda x=t: self._on_type_change(x))
            btn.pack(side="left", padx=4)
            if t == "Expense":
                btn.configure(fg_color=COLORS["accent_red"])
        self._type_buttons = type_row

        # Dynamic fields container
        self._dynamic_frame = ctk.CTkFrame(form, fg_color="transparent")
        self._dynamic_frame.pack(fill="x")

        self._on_type_change("Expense")

    def _pick_txn_date(self):
        dlg = DatePickerDialog(self)
        if dlg.result:
            self._txn_date_var.set(dlg.result.isoformat())

    def _on_type_change(self, txn_type):
        self._txn_type_var.set(txn_type)

        # Update button highlight
        colors_map = {"Expense": COLORS["accent_red"],
                       "Credit":  COLORS["accent_green"],
                       "Debit":   COLORS["accent_orange"]}
        for btn in self._type_buttons.winfo_children():
            t = btn.cget("text")
            btn.configure(fg_color=colors_map[t] if t == txn_type else COLORS["bg_input"])

        # Clear dynamic
        for w in self._dynamic_frame.winfo_children():
            w.destroy()

        self._txn_subtype_var = ctk.StringVar(value="")
        self._txn_category_var = ctk.StringVar(value="")
        self._txn_person_var = ctk.StringVar(value="")
        self._txn_settle_date_var = ctk.StringVar(value="")

        if txn_type == "Expense":
            self._build_expense_fields()
        elif txn_type == "Credit":
            self._build_credit_fields()
        else:
            self._build_debit_fields()

    def _build_expense_fields(self):
        f = self._dynamic_frame

        SectionLabel(f, "Category").pack(anchor="w", pady=(0, 4))
        cat_row = ctk.CTkFrame(f, fg_color="transparent")
        cat_row.pack(fill="x", pady=(0, 12))

        cats = self._get_user_categories()
        self._cat_dropdown = ModernDropdown(cat_row, cats,
                                             variable=self._txn_category_var)
        self._cat_dropdown.pack(side="left", fill="x", expand=True)
        ModernButton(cat_row, "+ Category",
                      command=self._add_category_popup, style="ghost",
                      width=120).pack(side="left", padx=8)

        self._build_amount_note(f)

    def _build_credit_fields(self):
        f = self._dynamic_frame

        SectionLabel(f, "Credit Type").pack(anchor="w", pady=(0, 4))
        sub_row = ctk.CTkFrame(f, fg_color="transparent")
        sub_row.pack(fill="x", pady=(0, 12))
        for s in ["Apna Paisa", "Borrowing"]:
            ctk.CTkButton(sub_row, text=s, width=130, height=38,
                           fg_color=COLORS["bg_input"], hover_color=COLORS["hover"],
                           corner_radius=10, font=FONTS["body"],
                           command=lambda x=s: self._on_subtype_change(x, f)
                           ).pack(side="left", padx=4)

        SectionLabel(f, "Person / Entity").pack(anchor="w", pady=(0, 4))
        self._person_entry = ModernEntry(f, placeholder="Name of person / company")
        self._person_entry.pack(fill="x", pady=(0, 12))

        self._settle_frame = ctk.CTkFrame(f, fg_color="transparent")
        # Shown dynamically

        self._build_amount_note(f)

    def _build_debit_fields(self):
        f = self._dynamic_frame

        SectionLabel(f, "Debit Type").pack(anchor="w", pady=(0, 4))
        sub_row = ctk.CTkFrame(f, fg_color="transparent")
        sub_row.pack(fill="x", pady=(0, 12))
        for s in ["Repay", "Lending"]:
            ctk.CTkButton(sub_row, text=s, width=130, height=38,
                           fg_color=COLORS["bg_input"], hover_color=COLORS["hover"],
                           corner_radius=10, font=FONTS["body"],
                           command=lambda x=s: self._on_subtype_change(x, f)
                           ).pack(side="left", padx=4)

        SectionLabel(f, "Person / Entity").pack(anchor="w", pady=(0, 4))
        self._person_entry = ModernEntry(f, placeholder="Name of person / company")
        self._person_entry.pack(fill="x", pady=(0, 12))

        self._settle_frame = ctk.CTkFrame(f, fg_color="transparent")

        self._build_amount_note(f)

    def _on_subtype_change(self, subtype, parent):
        self._txn_subtype_var.set(subtype)

        # Update button colours
        for btn in self._find_buttons_in(parent):
            if btn.cget("text") in ["Borrowing", "Lending", "Apna Paisa", "Repay"]:
                btn.configure(fg_color=COLORS["accent_blue"]
                               if btn.cget("text") == subtype
                               else COLORS["bg_input"])

        # Show / hide settlement date
        if hasattr(self, "_settle_frame"):
            for w in self._settle_frame.winfo_children():
                w.destroy()
            if subtype in ("Borrowing", "Lending"):
                SectionLabel(self._settle_frame, "Settlement Date").pack(anchor="w", pady=(0, 4))
                settle_row = ctk.CTkFrame(self._settle_frame, fg_color="transparent")
                settle_row.pack(fill="x", pady=(0, 12))
                settle_lbl = ctk.CTkLabel(settle_row, textvariable=self._txn_settle_date_var,
                                           font=FONTS["body"], text_color=COLORS["text_primary"],
                                           fg_color=COLORS["bg_input"], corner_radius=10,
                                           width=180, height=42)
                self._txn_settle_date_var.set("Select date...")
                settle_lbl.pack(side="left")
                ModernButton(settle_row, "📅 Pick", style="ghost",
                              command=self._pick_settle_date).pack(side="left", padx=8)
                self._settle_frame.pack(fill="x")
            else:
                self._settle_frame.pack_forget()

    def _find_buttons_in(self, frame):
        result = []
        for w in frame.winfo_children():
            if isinstance(w, ctk.CTkButton):
                result.append(w)
            result.extend(self._find_buttons_in(w))
        return result

    def _pick_settle_date(self):
        dlg = DatePickerDialog(self)
        if dlg.result:
            self._txn_settle_date_var.set(dlg.result.isoformat())

    def _build_amount_note(self, f):
        SectionLabel(f, "Amount (₹)").pack(anchor="w", pady=(0, 4))
        self._amount_entry = ModernEntry(f, placeholder="0.00")
        self._amount_entry.pack(fill="x", pady=(0, 12))

        SectionLabel(f, "Note (optional)").pack(anchor="w", pady=(0, 4))
        self._note_entry = ctk.CTkTextbox(f, fg_color=COLORS["bg_input"],
                                           border_color=COLORS["border"],
                                           border_width=1, corner_radius=10,
                                           height=80, font=FONTS["body"],
                                           text_color=COLORS["text_primary"])
        self._note_entry.pack(fill="x", pady=(0, 20))

        ModernButton(f, "✅ Add Transaction", command=self._submit_transaction,
                      style="success").pack(anchor="e")

    def _get_user_categories(self):
        cats = list(self.default_categories)
        rows = self.db.fetchall(
            "SELECT category FROM custom_categories WHERE user_id=? ORDER BY category",
            (self.current_user_id,)
        )
        cats.extend(r["category"] for r in rows)
        return cats

    def _add_category_popup(self):
        dlg = ctk.CTkInputDialog(text="New category name:", title="Add Category")
        name = dlg.get_input()
        if name and name.strip():
            name = name.strip().title()
            try:
                self.db.execute(
                    "INSERT INTO custom_categories (user_id, category) VALUES (?, ?)",
                    (self.current_user_id, name)
                )
                cats = self._get_user_categories()
                self._cat_dropdown.configure(values=cats)
                self._txn_category_var.set(name)
                messagebox.showinfo("Done", f"Category '{name}' added!")
            except sqlite3.IntegrityError:
                messagebox.showerror("Error", "Category already exists")

    def _submit_transaction(self):
        txn_type = self._txn_type_var.get()
        txn_date = self._txn_date_var.get()
        subtype = getattr(self, "_txn_subtype_var", ctk.StringVar()).get()
        category = getattr(self, "_txn_category_var", ctk.StringVar()).get()
        person = ""
        if hasattr(self, "_person_entry"):
            person = self._person_entry.get().strip()
        amount_str = self._amount_entry.get().strip()
        note = self._note_entry.get("1.0", "end").strip()

        if not amount_str:
            messagebox.showerror("Error", "Please enter an amount")
            return
        try:
            amount = float(amount_str)
            if amount <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Enter a valid amount > 0")
            return

        if txn_type == "Expense" and not category:
            messagebox.showerror("Error", "Please select a category")
            return
        if txn_type in ("Credit", "Debit") and not person:
            messagebox.showerror("Error", "Please enter the person/entity name")
            return

        # Insert transaction
        self.db.execute("""
            INSERT INTO transactions (user_id, date, type, subtype, category, person, amount, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (self.current_user_id, txn_date, txn_type, subtype or None,
              category or None, person or None, amount, note or None))
        txn_id = self.db.cursor.lastrowid

        # Udhaar record
        settle_date = getattr(self, "_txn_settle_date_var", ctk.StringVar()).get()
        if subtype in ("Borrowing", "Lending"):
            direction = "took" if subtype == "Borrowing" else "gave"
            sd = settle_date if settle_date not in ("", "Select date...") else None
            self.db.execute("""
                INSERT INTO udhaar (user_id, transaction_id, direction, person, amount,
                                    settlement_date, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (self.current_user_id, txn_id, direction, person, amount, sd, note or None))

        messagebox.showinfo("Success", "Transaction added successfully! ✅")
        self._show_add_transaction()

    # ── VIEW TRANSACTIONS ──

    def _show_transactions(self):
        self._clear_content()

        top = ctk.CTkFrame(self._content, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(16, 8))
        ctk.CTkLabel(top, text="All Transactions", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(side="left")

        start, end = self._get_date_filter()
        rows = self.db.fetchall("""
            SELECT transaction_id, date, type, subtype, category, person, amount, note
            FROM transactions WHERE user_id=? AND date BETWEEN ? AND ?
            ORDER BY date DESC, transaction_id DESC
        """, (self.current_user_id, start, end))

        scroll = ctk.CTkScrollableFrame(self._content, fg_color=COLORS["bg_dark"])
        scroll.pack(fill="both", expand=True, padx=24, pady=8)

        # Header
        hdr = ctk.CTkFrame(scroll, fg_color=COLORS["bg_card"], corner_radius=10)
        hdr.pack(fill="x", pady=(0, 4))
        for txt, w in [("Date", 110), ("Type", 90), ("Category/Person", 180),
                        ("Note", 200), ("Amount", 120)]:
            ctk.CTkLabel(hdr, text=txt, width=w, font=FONTS["small"],
                          text_color=COLORS["text_secondary"]).pack(side="left", padx=8, pady=10)

        if not rows:
            ctk.CTkLabel(scroll, text="No transactions found", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=32)
            return

        for r in rows:
            row_f = ctk.CTkFrame(scroll, fg_color=COLORS["bg_card"], corner_radius=10)
            row_f.pack(fill="x", pady=2)
            row_f.bind("<Enter>", lambda e, f=row_f: f.configure(fg_color=COLORS["hover"]))
            row_f.bind("<Leave>", lambda e, f=row_f: f.configure(fg_color=COLORS["bg_card"]))

            color = (COLORS["accent_red"] if r["type"] == "Expense"
                     else COLORS["accent_green"] if r["type"] == "Credit"
                     else COLORS["accent_orange"])
            sign = "-" if r["type"] == "Expense" else "+"

            label = r["category"] or r["person"] or (r["subtype"] or "")
            display_type = "Income" if r["type"] == "Credit" and r["subtype"] != "Borrowing" else r["type"]
            note_text = (r["note"] or "")[:40]

            for txt, w in [(r["date"], 110), (display_type, 90), (label, 180), (note_text, 200)]:
                ctk.CTkLabel(row_f, text=txt, width=w, font=FONTS["small"],
                              text_color=COLORS["text_primary"]).pack(side="left", padx=8, pady=8)
            ctk.CTkLabel(row_f, text=f"{sign}₹{r['amount']:,.0f}", width=120,
                          font=FONTS["body"], text_color=color).pack(side="left", padx=8)

            # Edit and delete controls
            ctk.CTkButton(row_f, text="✎", width=32, height=30,
                           fg_color="transparent", hover_color=COLORS["accent_blue"],
                           font=FONTS["tiny"], text_color=COLORS["text_secondary"],
                           command=lambda txn=dict(r): self._edit_transaction(txn)
                           ).pack(side="right", padx=(2, 8))
            ctk.CTkButton(row_f, text="✕", width=30, height=30,
                           fg_color="transparent", hover_color=COLORS["accent_red"],
                           font=FONTS["tiny"], text_color=COLORS["text_muted"],
                           command=lambda tid=r["transaction_id"]: self._delete_transaction(tid)
                           ).pack(side="right", padx=2)

    def _edit_transaction(self, txn):
        """Edit the date, amount and descriptive fields of an existing transaction."""
        dlg = ctk.CTkToplevel(self)
        dlg.title("Edit Transaction")
        dlg.geometry("500x590")
        dlg.minsize(460, 540)
        dlg.configure(fg_color=COLORS["bg_dark"])
        dlg.transient(self)
        dlg.grab_set()

        scroll = ctk.CTkScrollableFrame(dlg, fg_color=COLORS["bg_dark"])
        scroll.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(scroll, text="Edit Transaction", font=FONTS["heading"],
                     text_color=COLORS["text_primary"]).pack(anchor="w", pady=(4, 16))

        def field(label, value, placeholder=""):
            SectionLabel(scroll, label).pack(anchor="w", pady=(8, 4))
            entry = ModernEntry(scroll, placeholder=placeholder)
            entry.pack(fill="x", pady=(0, 4))
            if value is not None:
                entry.insert(0, str(value))
            return entry

        date_entry = field("Date (YYYY-MM-DD)", txn["date"])
        amount_entry = field("Amount (₹)", f"{float(txn['amount']):.2f}")
        category_entry = field("Category", txn["category"] or "", "e.g. Food")
        person_entry = field("Person / Entity", txn["person"] or "", "Optional")
        note_box = ctk.CTkTextbox(scroll, fg_color=COLORS["bg_input"],
                                  border_color=COLORS["border"], border_width=1,
                                  corner_radius=10, height=90, font=FONTS["body"],
                                  text_color=COLORS["text_primary"])
        SectionLabel(scroll, "Note").pack(anchor="w", pady=(8, 4))
        note_box.pack(fill="x", pady=(0, 12))
        note_box.insert("1.0", txn["note"] or "")

        def save():
            new_date = date_entry.get().strip()
            try:
                datetime.strptime(new_date, "%Y-%m-%d")
                amount = float(amount_entry.get().strip())
                if amount <= 0:
                    raise ValueError
            except (ValueError, TypeError):
                messagebox.showerror("Invalid details", "Enter a valid date (YYYY-MM-DD) and amount greater than zero.", parent=dlg)
                return
            category = category_entry.get().strip() or None
            person = person_entry.get().strip() or None
            note = note_box.get("1.0", "end").strip() or None
            if txn["type"] == "Expense" and not category:
                messagebox.showerror("Missing category", "Please enter a category for this expense.", parent=dlg)
                return
            if txn["type"] in ("Credit", "Debit") and not person:
                messagebox.showerror("Missing person", "Please enter a person/entity for this transaction.", parent=dlg)
                return
            self.db.execute("""
                UPDATE transactions SET date=?, amount=?, category=?, person=?, note=?
                WHERE transaction_id=? AND user_id=?
            """, (new_date, amount, category, person, note,
                  txn["transaction_id"], self.current_user_id))
            self.db.execute("""
                UPDATE udhaar SET person=?, amount=?, note=?
                WHERE transaction_id=? AND user_id=?
            """, (person or "", amount, note, txn["transaction_id"], self.current_user_id))
            dlg.destroy()
            self._show_transactions()

        ModernButton(scroll, "Save Changes", command=save, style="success").pack(anchor="e", pady=12)

    def _delete_transaction(self, tid):
        if messagebox.askyesno("Confirm", "Delete this transaction?"):
            self.db.execute("DELETE FROM udhaar WHERE transaction_id=? AND user_id=?",
                            (tid, self.current_user_id))
            self.db.execute("DELETE FROM transactions WHERE transaction_id=? AND user_id=?",
                            (tid, self.current_user_id))
            self._show_transactions()

    # ── REPORTS ──

    def _show_reports(self):
        self._refresh_current_view = self._show_reports
        scroll = self._content_scroll()

        ctk.CTkLabel(scroll, text="Financial Reports", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=24, pady=(16, 8))

        start, end = self._get_date_filter()

        # Category expenses
        cat_card = Card(scroll)
        cat_card.pack(fill="x", padx=24, pady=8)
        ctk.CTkLabel(cat_card, text="Expenses by Category", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 4))

        data = self._get_category_expenses()
        if data:
            for cat, amt in data:
                row_f = ctk.CTkFrame(cat_card, fg_color="transparent")
                row_f.pack(fill="x", padx=16, pady=3)
                ctk.CTkLabel(row_f, text=cat, font=FONTS["body"],
                              text_color=COLORS["text_primary"]).pack(side="left")
                ctk.CTkLabel(row_f, text=f"₹{amt:,.0f}", font=FONTS["subhead"],
                              text_color=COLORS["accent_red"]).pack(side="right")
        else:
            ctk.CTkLabel(cat_card, text="No data", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=12)

        ctk.CTkFrame(cat_card, fg_color=COLORS["border"], height=1).pack(fill="x", padx=16, pady=8)

        # Credit vs Debit
        cd_card = Card(scroll)
        cd_card.pack(fill="x", padx=24, pady=8)
        ctk.CTkLabel(cd_card, text="Credit vs Debit Summary", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 4))

        for txn_type, color in [("Credit", COLORS["accent_green"]), ("Debit", COLORS["accent_orange"])]:
            row = self.db.fetchone(
                "SELECT COALESCE(SUM(amount),0) as t FROM transactions "
                "WHERE user_id=? AND type=? AND date BETWEEN ? AND ?",
                (self.current_user_id, txn_type, start, end)
            )
            row_f = ctk.CTkFrame(cd_card, fg_color="transparent")
            row_f.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(row_f, text=txn_type, font=FONTS["body"],
                          text_color=COLORS["text_primary"]).pack(side="left")
            ctk.CTkLabel(row_f, text=f"₹{row['t']:,.0f}", font=FONTS["subhead"],
                          text_color=color).pack(side="right")
        ctk.CTkFrame(cd_card, fg_color=COLORS["border"], height=1).pack(fill="x", padx=16, pady=8)

        # Udhaar summary
        udh_card = Card(scroll)
        udh_card.pack(fill="x", padx=24, pady=(8, 24))
        ctk.CTkLabel(udh_card, text="Udhaar Summary", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 4))

        for status, color in [("Pending", COLORS["accent_orange"]),
                               ("Cleared", COLORS["accent_green"]),
                               ("Paid", COLORS["accent_blue"])]:
            row = self.db.fetchone(
                "SELECT COUNT(*) as cnt, COALESCE(SUM(amount),0) as t FROM udhaar "
                "WHERE user_id=? AND status=?", (self.current_user_id, status)
            )
            row_f = ctk.CTkFrame(udh_card, fg_color="transparent")
            row_f.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(row_f, text=f"{status} ({row['cnt']})", font=FONTS["body"],
                          text_color=COLORS["text_primary"]).pack(side="left")
            ctk.CTkLabel(row_f, text=f"₹{row['t']:,.0f}", font=FONTS["subhead"],
                          text_color=color).pack(side="right")
        ctk.CTkFrame(udh_card, fg_color=COLORS["border"], height=1).pack(fill="x", padx=16, pady=8)

    # ── BUDGET ──

    def _show_budget(self):
        self._clear_content()
        scroll = ctk.CTkScrollableFrame(self._content, fg_color=COLORS["bg_dark"])
        scroll.pack(fill="both", expand=True, padx=24, pady=16)

        ctk.CTkLabel(scroll, text="Budget Manager", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", pady=(0, 8))

        month_str = date.today().strftime("%Y-%m")

        # Monthly income setter
        inc_card = Card(scroll)
        inc_card.pack(fill="x", pady=8)
        ctk.CTkLabel(inc_card, text="Monthly Income", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 4))

        row = self.db.fetchone(
            "SELECT amount FROM monthly_income WHERE user_id=? AND month=?",
            (self.current_user_id, month_str)
        )
        current_income = row["amount"] if row else 0

        inc_row = ctk.CTkFrame(inc_card, fg_color="transparent")
        inc_row.pack(fill="x", padx=16, pady=(0, 16))
        inc_entry = ModernEntry(inc_row, placeholder="Monthly income amount")
        inc_entry.pack(side="left", fill="x", expand=True)
        if current_income:
            inc_entry.insert(0, str(int(current_income)))

        def save_income():
            val = inc_entry.get().strip()
            try:
                amt = float(val)
                self.db.execute("""
                    INSERT INTO monthly_income (user_id, month, amount) VALUES (?, ?, ?)
                    ON CONFLICT(user_id, month) DO UPDATE SET amount=excluded.amount
                """, (self.current_user_id, month_str, amt))
                messagebox.showinfo("Saved", f"Monthly planned income set to ₹{amt:,.0f}. Record actual income under Add Transaction → Credit → Apna Paisa.")
            except ValueError:
                messagebox.showerror("Error", "Enter a valid amount")

        ModernButton(inc_row, "Save", command=save_income, width=100).pack(side="left", padx=8)

        # Category budgets
        bud_card = Card(scroll)
        bud_card.pack(fill="x", pady=(8, 24))
        ctk.CTkLabel(bud_card, text="Category Budgets", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 8))

        cats = self._get_user_categories()
        start, end = date.today().replace(day=1).isoformat(), date.today().isoformat()

        for cat in cats:
            row_f = ctk.CTkFrame(bud_card, fg_color="transparent")
            row_f.pack(fill="x", padx=16, pady=4)

            # Current spend
            exp_row = self.db.fetchone(
                "SELECT COALESCE(SUM(amount),0) as t FROM transactions "
                "WHERE user_id=? AND type='Expense' AND category=? AND date BETWEEN ? AND ?",
                (self.current_user_id, cat, start, end)
            )
            spent = exp_row["t"] if exp_row else 0

            # Budget limit
            brow = self.db.fetchone(
                "SELECT limit_amount FROM budgets WHERE user_id=? AND month=? AND category=?",
                (self.current_user_id, month_str, cat)
            )
            limit = brow["limit_amount"] if brow else 0

            ctk.CTkLabel(row_f, text=cat, width=130, font=FONTS["body"],
                          text_color=CATEGORY_COLORS.get(cat, COLORS["text_primary"])
                          ).pack(side="left")

            limit_entry = ModernEntry(row_f, placeholder="Budget limit", width=120)
            limit_entry.pack(side="left", padx=8)
            if limit:
                limit_entry.insert(0, str(int(limit)))

            def save_budget(c=cat, e=limit_entry):
                val = e.get().strip()
                try:
                    amt = float(val)
                    self.db.execute("""
                        INSERT INTO budgets (user_id, month, category, limit_amount)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id, month, category) DO UPDATE SET limit_amount=excluded.limit_amount
                    """, (self.current_user_id, month_str, c, amt))
                    messagebox.showinfo("Saved", f"Budget for {c} set to ₹{amt:,.0f}")
                except ValueError:
                    messagebox.showerror("Error", "Enter a valid amount")

            ModernButton(row_f, "Set", command=save_budget, width=60,
                          style="ghost").pack(side="left", padx=4)

            if limit:
                pct = min(spent / limit * 100, 100)
                bar_color = COLORS["accent_red"] if pct > 80 else COLORS["accent_green"]
                ctk.CTkProgressBar(row_f, width=100, height=8,
                                    fg_color=COLORS["bg_input"],
                                    progress_color=bar_color).set(pct / 100)
                ctk.CTkLabel(row_f, text=f"₹{spent:,.0f} / ₹{limit:,.0f}",
                              font=FONTS["tiny"], text_color=COLORS["text_secondary"]).pack(side="left", padx=8)

        ctk.CTkFrame(bud_card, fg_color=COLORS["border"], height=1).pack(fill="x", padx=16, pady=(4, 8))

    # ── UDHAAR/ Loan ──

    def _show_udhaar(self):
        self._clear_content()
        scroll = ctk.CTkScrollableFrame(self._content, fg_color=COLORS["bg_dark"])
        scroll.pack(fill="both", expand=True, padx=24, pady=16)

        top = ctk.CTkFrame(scroll, fg_color="transparent")
        top.pack(fill="x", pady=(0, 16))
        ctk.CTkLabel(top, text="Udhaar Manager 🤝", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(side="left")

        # Stats
        stats_row = ctk.CTkFrame(scroll, fg_color="transparent")
        stats_row.pack(fill="x", pady=(0, 16))
        stats_row.grid_columnconfigure((0, 1, 2), weight=1)

        for i, (label, direction, color) in enumerate([
            ("I Lent", "gave", COLORS["accent_orange"]),
            ("I Borrowed", "took", COLORS["accent_blue"]),
        ]):
            row = self.db.fetchone(
                "SELECT COALESCE(SUM(amount),0) as t FROM udhaar "
                "WHERE user_id=? AND direction=? AND status='Pending'",
                (self.current_user_id, direction)
            )
            StatCard(stats_row, label, f"₹{row['t']:,.0f}", "🤝", color).grid(
                row=0, column=i, padx=6, sticky="nsew")

        # Filter tabs
        self._udhaar_filter = ctk.StringVar(value="All")
        tab_row = ctk.CTkFrame(scroll, fg_color="transparent")
        tab_row.pack(fill="x", pady=(0, 8))
        for f in ["All", "Pending", "Cleared", "Paid"]:
            ctk.CTkButton(tab_row, text=f, width=90, height=32,
                           fg_color=COLORS["accent_blue"] if f == "All" else COLORS["bg_input"],
                           hover_color=COLORS["hover"], font=FONTS["tiny"], corner_radius=8,
                           command=lambda x=f: self._filter_udhaar(x)
                           ).pack(side="left", padx=4)

        # Table
        self._udhaar_list_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self._udhaar_list_frame.pack(fill="x")
        self._render_udhaar_list("All")

    def _filter_udhaar(self, f):
        self._udhaar_filter.set(f)
        for w in self._udhaar_list_frame.winfo_children():
            w.destroy()
        self._render_udhaar_list(f)

    def _render_udhaar_list(self, status_filter):
        f = self._udhaar_list_frame

        q = "SELECT * FROM udhaar WHERE user_id=?"
        params = [self.current_user_id]
        if status_filter != "All":
            q += " AND status=?"
            params.append(status_filter)
        q += " ORDER BY settlement_date ASC, created_at DESC"

        rows = self.db.fetchall(q, params)

        if not rows:
            ctk.CTkLabel(f, text="Nothing to show here 🎉", font=FONTS["body"],
                          text_color=COLORS["text_muted"]).pack(pady=24)
            return

        for r in rows:
            card = ctk.CTkFrame(f, fg_color=COLORS["bg_card"], corner_radius=12,
                                  border_width=1, border_color=COLORS["border"])
            card.pack(fill="x", pady=4)

            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=16, pady=12)

            direction_icon = "📤" if r["direction"] == "gave" else "📥"
            direction_text = "Lent to" if r["direction"] == "gave" else "Borrowed from"
            ctk.CTkLabel(info, text=f"{direction_icon}  {direction_text} {r['person']}",
                          font=FONTS["subhead"], text_color=COLORS["text_primary"]).pack(anchor="w")

            details = []
            if r["settlement_date"]:
                sd = datetime.strptime(r["settlement_date"], "%Y-%m-%d").date()
                days = (sd - date.today()).days
                due_str = f"Due: {r['settlement_date']}"
                if days < 0:
                    due_str += f"  ⚠️ Overdue by {-days}d"
                elif days <= 3:
                    due_str += f"  ⏰ {days}d left"
                details.append(due_str)
            if r["note"]:
                details.append(r["note"][:50])
            ctk.CTkLabel(info, text="  •  ".join(details), font=FONTS["tiny"],
                          text_color=COLORS["text_secondary"]).pack(anchor="w", pady=2)

            right = ctk.CTkFrame(card, fg_color="transparent")
            right.pack(side="right", padx=16, pady=12)

            status_color = {
                "Pending": COLORS["accent_orange"],
                "Cleared": COLORS["accent_green"],
                "Paid":    COLORS["accent_blue"],
            }.get(r["status"], COLORS["text_muted"])

            ctk.CTkLabel(right, text=f"₹{r['amount']:,.0f}", font=FONTS["subhead"],
                          text_color=COLORS["accent_orange"]).pack()
            ctk.CTkLabel(right, text=r["status"], font=FONTS["tiny"],
                          text_color=status_color).pack(pady=4)

            if r["status"] == "Pending":
                new_status = "Paid" if r["direction"] == "gave" else "Cleared"
                ModernButton(right, f"Mark {new_status}", style="success", width=120, height=32,
                              command=lambda rid=r["id"], ns=new_status: self._mark_udhaar(rid, ns)
                              ).pack()

    def _mark_udhaar(self, uid, status):
        self.db.execute("UPDATE udhaar SET status=? WHERE id=?", (status, uid))
        self._show_udhaar()

    # ── PROFILE ──

    def _show_profile(self):
        self._clear_content()

        scroll = ctk.CTkScrollableFrame(self._content, fg_color=COLORS["bg_dark"])
        scroll.pack(fill="both", expand=True, padx=24, pady=16)

        ctk.CTkLabel(scroll, text="Profile", font=FONTS["heading"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", pady=(0, 16))

        card = Card(scroll)
        card.pack(fill="x", pady=4)

        ctk.CTkLabel(card, text="👤", font=("Segoe UI", 48)).pack(pady=(24, 4))
        ctk.CTkLabel(card, text=self.current_username, font=FONTS["title"],
                      text_color=COLORS["text_primary"]).pack()

        row = self.db.fetchone(
            "SELECT email FROM users WHERE user_id=?", (self.current_user_id,)
        )
        email = row["email"] if row and row["email"] else "Not set"
        ctk.CTkLabel(card, text=f"✉️  {email}", font=FONTS["body"],
                      text_color=COLORS["text_secondary"]).pack(pady=(4, 24))

        # Stats
        txn_row = self.db.fetchone(
            "SELECT COUNT(*) as cnt FROM transactions WHERE user_id=?", (self.current_user_id,))
        udh_row = self.db.fetchone(
            "SELECT COUNT(*) as cnt FROM udhaar WHERE user_id=?", (self.current_user_id,))

        stats_f = ctk.CTkFrame(card, fg_color="transparent")
        stats_f.pack(pady=(0, 24))
        for lbl, val in [("Transactions", txn_row["cnt"]),
                           ("Udhaar Records", udh_row["cnt"])]:
            sf = ctk.CTkFrame(stats_f, fg_color=COLORS["bg_input"], corner_radius=10)
            sf.pack(side="left", padx=8)
            ctk.CTkLabel(sf, text=str(val), font=FONTS["heading"],
                          text_color=COLORS["accent_blue"]).pack(padx=20, pady=(12, 4))
            ctk.CTkLabel(sf, text=lbl, font=FONTS["tiny"],
                          text_color=COLORS["text_secondary"]).pack(padx=20, pady=(0, 12))

        # Change password
        pw_card = Card(scroll)
        pw_card.pack(fill="x", pady=(8, 24))
        ctk.CTkLabel(pw_card, text="Change Password", font=FONTS["subhead"],
                      text_color=COLORS["text_primary"]).pack(anchor="w", padx=16, pady=(16, 8))

        form = ctk.CTkFrame(pw_card, fg_color="transparent")
        form.pack(fill="x", padx=16, pady=(0, 16))

        old_pw = ModernEntry(form, placeholder="Current password", show="•")
        old_pw.pack(fill="x", pady=(0, 8))
        new_pw = ModernEntry(form, placeholder="New password", show="•")
        new_pw.pack(fill="x", pady=(0, 8))
        conf_pw = ModernEntry(form, placeholder="Confirm new password", show="•")
        conf_pw.pack(fill="x", pady=(0, 12))

        def change_pw():
            o, n, c = old_pw.get(), new_pw.get(), conf_pw.get()
            row = self.db.fetchone(
                "SELECT user_id FROM users WHERE user_id=? AND password=?",
                (self.current_user_id, self.db.hash_password(o))
            )
            if not row:
                messagebox.showerror("Error", "Incorrect current password")
                return
            if n != c:
                messagebox.showerror("Error", "Passwords don't match")
                return
            if len(n) < 6:
                messagebox.showerror("Error", "Password must be ≥ 6 characters")
                return
            self.db.execute(
                "UPDATE users SET password=? WHERE user_id=?",
                (self.db.hash_password(n), self.current_user_id)
            )
            messagebox.showinfo("Done", "Password changed!")
            old_pw.delete(0, "end"); new_pw.delete(0, "end"); conf_pw.delete(0, "end")

        ModernButton(form, "Update Password", command=change_pw).pack(anchor="e")

    # ── LOGOUT ───

    def _logout(self):
        self.current_user_id = None
        self.current_username = None
        self.sidebar_visible = False
        self._show_login()

    def run(self):
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.mainloop()

    def _on_close(self):
        self.db.close()
        self.destroy()


if __name__ == "__main__":
    app = FinanceApp()
    app.run()
