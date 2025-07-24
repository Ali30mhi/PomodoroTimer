import tkinter as tk
import time
import winsound  # This is for Windows, use pygame or another library for other OS.

class PomodoroTimer:
    def __init__(self, root):
        self.root = root
        self.root.title("Pomodoro Timer")
        
        # Set timer durations (Pomodoro session is 25 minutes, Break is 5 minutes)
        self.pomodoro_duration = 25 * 60
        self.break_duration = 5 * 60
        self.current_time = self.pomodoro_duration
        self.timer_running = False

        # Create UI components
        self.time_label = tk.Label(root, text=self.format_time(self.current_time), font=("Arial", 30), padx=20, pady=20)
        self.time_label.pack()

        self.start_button = tk.Button(root, text="Start", font=("Arial", 15), command=self.start_timer)
        self.start_button.pack(pady=5)
        
        self.stop_button = tk.Button(root, text="Stop", font=("Arial", 15), command=self.stop_timer)
        self.stop_button.pack(pady=5)

        self.reset_button = tk.Button(root, text="Reset", font=("Arial", 15), command=self.reset_timer)
        self.reset_button.pack(pady=5)

    def format_time(self, seconds):
        """Format time in MM:SS format."""
        minutes = seconds // 60
        seconds = seconds % 60
        return f"{minutes:02}:{seconds:02}"

    def update_timer(self):
        """Update the timer every second."""
        if self.timer_running:
            if self.current_time > 0:
                self.current_time -= 1
                self.time_label.config(text=self.format_time(self.current_time))
                self.root.after(1000, self.update_timer)
            else:
                self.timer_running = False
                self.time_up()

    def start_timer(self):
        """Start the Pomodoro timer or break."""
        if not self.timer_running:
            self.timer_running = True
            self.update_timer()
            self.start_button.config(state="disabled")
            self.stop_button.config(state="normal")

    def stop_timer(self):
        """Stop the timer."""
        self.timer_running = False
        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")

    def reset_timer(self):
        """Reset the timer to its initial state."""
        self.current_time = self.pomodoro_duration
        self.time_label.config(text=self.format_time(self.current_time))
        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")

    def time_up(self):
        """Play a sound and flash the window when the timer is done."""
        self.flash_window()
        self.play_sound()

        # Switch between Pomodoro and Break
        if self.current_time == 0:
            self.current_time = self.break_duration
            self.time_label.config(text=self.format_time(self.current_time))
            self.start_button.config(state="normal")
            self.stop_button.config(state="disabled")

    def flash_window(self):
        """Flash the window to get the user's attention."""
        for _ in range(5):
            self.root.after(500, lambda: self.root.attributes("-topmost", True))
            self.root.after(1000, lambda: self.root.attributes("-topmost", False))

    def play_sound(self):
        """Play a sound when the session ends."""
        # Play sound for 1000 ms
        winsound.Beep(1000, 1000)

# Create the main window
root = tk.Tk()
pomodoro = PomodoroTimer(root)

# Start the Tkinter event loop
root.mainloop()
