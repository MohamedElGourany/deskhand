"""Invented requests for trying the app."""

from .models import NewRequest
from .store import Store

SAMPLES = [
    (
        "p.meier@lakeside.example",
        "Projector in 203 stays black",
        "Hi, my lesson starts in 10 minutes and the projector in room 203 only shows a black screen. "
        "The laptop is connected with HDMI. The whole class is waiting.",
    ),
    (
        "noah.b@lakeside.example",
        "Wifi on my phone",
        "Hello, since I changed my password yesterday my phone doesn't connect to the school wifi anymore. "
        "It keeps saying wrong password.",
    ),
    (
        "elif.k@lakeside.example",
        "I think I did something stupid",
        "I got a mail that my mailbox is full and clicked the link and typed in my password. "
        "Now I'm not sure it was really from you.",
    ),
    (
        "s.rossi@lakeside.example",
        "GeoGebra for class 9b",
        "Dear helpdesk, could you install GeoGebra Classic on the laptops of class 9b? "
        "We would need it for the geometry unit after the winter break.",
    ),
    (
        "jonas.w@lakeside.example",
        "Lost badge",
        "I lost my badge somewhere between the gym and the bus stop. What do I have to do and how much is a new one?",
    ),
    (
        "mira.t@lakeside.example",
        "Locker",
        "My locker in the basement doesn't close properly. Can I have a different one?",
    ),
]


def add_samples(store: Store) -> None:
    if store.requests(limit=1):
        return
    for sender, subject, body in SAMPLES:
        store.add(NewRequest(sender=sender, subject=subject, body=body))
