import tkinter as tk
from tkinter import ttk
import queue

class SplashScreen:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Hanger Detection System")
        self.root.geometry("420x200")
        self.root.resizable(False, False)
        self.root.overrideredirect(True)

        x = (self.root.winfo_screenwidth() // 2) - 210
        y = (self.root.winfo_screenheight() // 2) - 100
        self.root.geometry(f"+{x}+{y}")

        self.label = tk.Label(
            self.root,
            text="Initializing system...\nPlease wait",
            font=("Segoe UI", 12)
        )
        self.label.pack(pady=20)

        self.progress = ttk.Progressbar(
            self.root,
            orient="horizontal",
            length=350,
            mode="determinate",
            maximum=100
        )
        self.progress.pack(pady=10)

        self.percent = tk.Label(self.root, text="0%")
        self.percent.pack()

        # 🔥 THREAD-SAFE QUEUE
        self.queue = queue.Queue()

        # 🔁 Start polling queue
        self.root.after(100, self.process_queue)

    def process_queue(self):
        try:
            while True:
                value, text = self.queue.get_nowait()
                self.progress["value"] = value
                self.percent.config(text=f"{value}%")
                if text:
                    self.label.config(text=text)
        except queue.Empty:
            pass

        self.root.after(100, self.process_queue)

    def update(self, value, text=None):
        self.queue.put((value, text))

    def close(self):
        self.root.destroy()

    def run(self):
        self.root.mainloop()
