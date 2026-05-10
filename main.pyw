import tkinter as tk
import ctypes
import time
import threading
import sys
import os
import json
from pynput import keyboard
from PIL import Image, ImageTk

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

if getattr(sys, 'frozen', False):
    application_path = os.path.dirname(sys.executable)
else:
    application_path = os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(application_path, "config.json")

# Enable high-resolution timers on Windows (1ms precision instead of 15ms default)
# This allows extremely low CPU usage while maintaining high CPS.
try:
    winmm = ctypes.WinDLL('winmm')
    winmm.timeBeginPeriod(1)
except Exception:
    pass

# Hide terminal window (if launched via python.exe)
try:
    hwnd = ctypes.windll.kernel32.GetConsoleWindow()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 0)
except Exception:
    pass

# Windows API constants for mouse clicks
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040

BUTTON_MAP = {
    "Left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "Right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "Middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP)
}

class ClickWorker(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app

    def run(self):
        while True:
            if self.app.running:
                try:
                    val_str = self.app.target_cps.get()
                    total_cps = int(val_str) if val_str else 100
                    if total_cps <= 0: total_cps = 1
                    if total_cps > 1000: total_cps = 1000
                except:
                    total_cps = 100
                
                # To prevent 100% CPU lockup, we use time.sleep().
                # With timeBeginPeriod(1), we can sleep for ~5ms accurately.
                # We target 200 Hz update loops to keep batches small and avoid Windows beeps.
                if total_cps <= 200:
                    batch_size = 1
                    delay = 1.0 / total_cps
                else:
                    batch_size = total_cps // 200
                    delay = 0.005 # 5ms
                
                btn = self.app.mouse_button.get()
                down_event, up_event = BUTTON_MAP.get(btn, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
                
                start_time = time.perf_counter()
                
                # Send the small batch of clicks
                for _ in range(batch_size):
                    ctypes.windll.user32.mouse_event(down_event, 0, 0, 0, 0)
                    ctypes.windll.user32.mouse_event(up_event, 0, 0, 0, 0)
                
                # Calculate how much time the batch took, then sleep the rest
                elapsed = time.perf_counter() - start_time
                sleep_time = delay - elapsed
                
                if sleep_time > 0:
                    time.sleep(sleep_time)
            else:
                time.sleep(0.05)

class AutoclickerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Froglocks Autoclicker")
        self.root.geometry("380x190")
        self.root.resizable(False, False)
        
        # Set Window Icon
        icon_path = resource_path("icon.png")
        if os.path.exists(icon_path):
            try:
                icon_raw = Image.open(icon_path)
                self.icon_img = ImageTk.PhotoImage(icon_raw)
                self.root.iconphoto(True, self.icon_img)
            except Exception:
                pass
        
        # Color palette
        self.bg_color = "#535e38"
        self.panel_color = "#5a624c"
        self.text_color = "#000000"
        self.highlight_color = "#575843"
        self.shadow_color = "#424241"
        
        self.root.tk_setPalette(background=self.bg_color, foreground=self.text_color,
                                activeBackground=self.panel_color, activeForeground=self.text_color)
        self.root.configure(bd=3, relief=tk.RAISED)

        self.running = False
        self.target_cps = tk.StringVar(value="100")
        self.mouse_button = tk.StringVar(value="Left")
        self.current_hotkey = keyboard.Key.f6
        self.hotkey_name = tk.StringVar(value="F6")
        self.listening_for_hotkey = False
        
        # Load user configuration
        self.load_config()
        
        # Setup change tracking to autosave config
        self.target_cps.trace_add("write", self.validate_cps)
        self.mouse_button.trace_add("write", lambda *args: self.save_config())
        
        self.setup_ui()
        
        # Only 1 thread is needed now because we fixed the CPU throttling
        self.click_thread = ClickWorker(self)
        self.click_thread.start()
        
        self.listener = keyboard.Listener(on_press=self.on_press)
        self.listener.start()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    config = json.load(f)
                    if "cps" in config:
                        self.target_cps.set(str(config["cps"]))
                    if "button" in config:
                        self.mouse_button.set(config["button"])
                    if "hotkey_str" in config and "hotkey_name" in config:
                        h_str = config["hotkey_str"]
                        if h_str.startswith("Key."):
                            self.current_hotkey = getattr(keyboard.Key, h_str.split(".")[1])
                        else:
                            self.current_hotkey = keyboard.KeyCode.from_char(h_str)
                        self.hotkey_name.set(config["hotkey_name"])
            except Exception:
                pass
                
    def save_config(self):
        try:
            h_str = ""
            if isinstance(self.current_hotkey, keyboard.Key):
                h_str = str(self.current_hotkey)
            elif hasattr(self.current_hotkey, 'char') and self.current_hotkey.char:
                h_str = self.current_hotkey.char
            else:
                h_str = str(self.current_hotkey).strip("'")
                
            config = {
                "cps": self.target_cps.get(),
                "button": self.mouse_button.get(),
                "hotkey_str": h_str,
                "hotkey_name": self.hotkey_name.get()
            }
            with open(CONFIG_FILE, "w") as f:
                json.dump(config, f)
        except Exception:
            pass

    def validate_cps(self, *args):
        val_str = self.target_cps.get()
        if not val_str:
            self.save_config()
            return
            
        if not val_str.isdigit():
            val_str = ''.join(filter(str.isdigit, val_str))
            self.target_cps.set(val_str)
            return
            
        if val_str:
            val = int(val_str)
            if val > 1000:
                self.target_cps.set("1000")
                
        self.save_config()

    def setup_ui(self):
        font_main = ("MS Sans Serif", 9)
        font_bold = ("MS Sans Serif", 10, "bold")
        
        # Load the image robustly using Pillow and scale it down to fit the window
        img_path = resource_path("title.png")
        if os.path.exists(img_path):
            raw_img = Image.open(img_path)
            # Scale to exactly 340px wide to fit the UI, maintaining aspect ratio
            target_width = 340
            aspect_ratio = raw_img.height / raw_img.width
            new_size = (target_width, max(1, int(target_width * aspect_ratio)))
            resized_img = raw_img.resize(new_size, Image.Resampling.LANCZOS)
            self.title_img = ImageTk.PhotoImage(resized_img)
            title_label = tk.Label(self.root, image=self.title_img, bg=self.bg_color)
        else:
            title_label = tk.Label(self.root, text="Froglocks Autoclicker", font=("MS Sans Serif", 14, "bold"), fg="#000000", bg=self.bg_color)
        title_label.pack(pady=5)
        
        settings_frame = tk.Frame(self.root, bd=2, relief=tk.SUNKEN, bg=self.panel_color)
        settings_frame.pack(fill=tk.X, padx=5, pady=2)
        
        inner_settings = tk.Frame(settings_frame, bg=self.panel_color)
        inner_settings.pack(padx=2, pady=2)
        
        tk.Label(inner_settings, text="Target CPS (1 - 1000):", font=font_main, bg=self.panel_color).grid(row=0, column=0, padx=2, pady=2, sticky=tk.W)
        cps_entry = tk.Entry(inner_settings, textvariable=self.target_cps, font=font_main, width=12, bd=2, relief=tk.SUNKEN)
        cps_entry.grid(row=0, column=1, padx=2, pady=2, sticky=tk.W)
        
        tk.Label(inner_settings, text="Mouse Button:", font=font_main, bg=self.panel_color).grid(row=1, column=0, padx=2, pady=2, sticky=tk.W)
        btn_menu = tk.OptionMenu(inner_settings, self.mouse_button, "Left", "Right", "Middle")
        btn_menu.config(font=font_main, bg=self.panel_color, bd=2, relief=tk.RAISED, highlightthickness=0)
        btn_menu.grid(row=1, column=1, padx=2, pady=2, sticky=tk.W)
        
        tk.Label(inner_settings, text="Toggle Hotkey:", font=font_main, bg=self.panel_color).grid(row=2, column=0, padx=2, pady=2, sticky=tk.W)
        self.hotkey_btn = tk.Button(inner_settings, textvariable=self.hotkey_name, font=font_main, width=10, command=self.set_hotkey, bd=2, relief=tk.RAISED)
        self.hotkey_btn.grid(row=2, column=1, padx=2, pady=2, sticky=tk.W)
        
        self.status_label = tk.Label(self.root, text="Status: STOPPED", font=font_bold, fg=self.shadow_color, bg=self.bg_color)
        self.status_label.pack(pady=2)
        
        tk.Label(self.root, text="Press the hotkey anytime to start/stop.", font=font_main, bg=self.bg_color).pack(pady=2)

    def set_hotkey(self):
        self.hotkey_name.set("Press Key...")
        self.listening_for_hotkey = True
        self.root.focus_set()

    def on_press(self, key):
        if self.listening_for_hotkey:
            self.current_hotkey = key
            try:
                name = key.char.upper()
            except AttributeError:
                name = str(key).replace('Key.', '').upper()
            
            self.root.after(0, self.hotkey_name.set, name)
            self.root.after(0, self.save_config)
            self.listening_for_hotkey = False
            return

        if key == self.current_hotkey:
            self.root.after(0, self.toggle_autoclicker)

    def toggle_autoclicker(self):
        self.running = not self.running
        if self.running:
            self.status_label.config(text="Status: RUNNING", fg="#aa0000")
        else:
            self.status_label.config(text="Status: STOPPED", fg=self.shadow_color)

if __name__ == "__main__":
    root = tk.Tk()
    app = AutoclickerApp(root)
    
    try:
        root.mainloop()
    finally:
        # Restore timer resolution on exit
        try:
            winmm.timeEndPeriod(1)
        except:
            pass
