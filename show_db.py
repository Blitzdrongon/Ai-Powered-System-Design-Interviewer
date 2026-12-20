import sqlite3
t = sqlite3.connect("data/transcription.db")
sid = t.execute("select id from sessions order by started_at desc limit 1").fetchone()[0]
print("session", sid, t.execute("select status from sessions where id=?", (sid,)).fetchone())
print("== questions")
for r in sqlite3.connect("data/questions.db").execute("select question_index, source, substr(text,1,100) from questions where session_id=? order by question_index", (sid,)): print(r)
print("== transcript")
for r in t.execute("select seq, speaker, kind, question_index, substr(text,1,100) from transcript where session_id=? order by seq", (sid,)): print(r)
