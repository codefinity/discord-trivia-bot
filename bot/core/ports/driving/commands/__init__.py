"""Commands: driving ports for the use cases that change something.

A command changes the database through the write side (SQLAlchemy), and
returns at most what the caller needs to reply: StartGame the new game's ID,
AskNextQuestion the ID of the round it asked, SubmitQuestion the new
question's ID. The caller then asks a query for anything it has to display.
"""
