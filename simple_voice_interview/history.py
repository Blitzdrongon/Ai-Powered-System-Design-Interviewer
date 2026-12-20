"""Read-only history. Listing never starts an evaluation."""
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path


def _rows(path, table, columns):
    path = Path(path).resolve()
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            return []
        # Fixed internal constants, never request parameters.
        return [dict(row) for row in conn.execute(f'SELECT {columns} FROM {table}')]


def list_history(transcript_path, evaluations_path, *, query='', status='all', offset=0, limit=12):
    sessions = _rows(transcript_path, 'sessions', 'id, room_name, status, started_at, ended_at')
    evaluations = _rows(evaluations_path, 'evaluations', 'session_id, room_name, status, updated_at, report_json')
    by_session = {row['session_id']: row for row in evaluations}
    seen = {row['id'] for row in sessions}
    candidates = [(s, by_session.get(s['id'])) for s in sessions]
    candidates.extend((None, e) for e in evaluations if e['session_id'] not in seen)
    by_room = {}
    for session, evaluation in candidates:
        room = session['room_name'] if session else evaluation['room_name']
        timestamp = session['started_at'] if session else evaluation['updated_at']
        current_status = evaluation['status'] if evaluation else (
            'interview_in_progress' if session['status'] == 'in_progress' else 'pending')
        score = None
        if evaluation and current_status == 'done' and evaluation['report_json']:
            try:
                report = json.loads(evaluation['report_json'])
                value = report.get('overall_score') if isinstance(report, dict) else None
                if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 10:
                    score = value
            except (ValueError, TypeError):
                pass
        item = dict(room_name=room, session_id=session['id'] if session else evaluation['session_id'],
                    started_at=session['started_at'] if session else None,
                    ended_at=session['ended_at'] if session else None,
                    updated_at=evaluation['updated_at'] if evaluation else None,
                    status=current_status, overall_score=score, sort_at=timestamp)
        if room not in by_room or (timestamp, item['session_id']) > (by_room[room]['sort_at'], by_room[room]['session_id']):
            by_room[room] = item
    items = sorted(by_room.values(), key=lambda item: (item['sort_at'], item['session_id']), reverse=True)
    term = query.strip().casefold()
    items = [item for item in items if (not term or term in item['room_name'].casefold())
             and (status == 'all' or item['status'] == status)]
    return {'items': items[offset:offset + limit], 'total': len(items), 'offset': offset, 'limit': limit}
