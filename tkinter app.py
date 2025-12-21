import random
import tkinter as tk
from tkinter import Tk,Label


class Game():
    def __init__(self):
        self.__window = tk.Tk()
        self.__window.geometry("500x500")
        self.__window.title("RPS")
        self.__window.config(bg="#9DD08A")

        self.choices = ["rock","scissors","paper"]

        self.button_paper = tk.Button(self.__window,text = "PAPER",width = 300)
        self.button_paper.pack()
        self.button_scissors = tk.Button(self.__window, text="SCISSORS", width=300)
        self.button_scissors.pack()
        self.button_rock = tk.Button(self.__window, text="ROCK", width=300,command = self.play_rock)
        self.button_rock.pack()

        self.message = tk.Label(self.__window)
        self.message.pack()

    def play_rock(self):
        computer = random.choice(self.choices)

        if computer == "rock":
            self.message["text"] = "you picked: rock\ncomputer picked: rock\n its a tie"
        elif computer == "paper":
            self.message["text"] = "you picked: paper\ncomputer picked: rock\n its a tie"

    def start(self):
        self.__window.mainloop()

log = Game()
log.start()