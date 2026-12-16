from __future__ import annotations

import time


def _card_by_id(board: dict, task_id: str) -> dict:
    for column in board['columns'].values():
        for card in column:
            if card['id'] == task_id:
                return card
    raise AssertionError(f'{task_id} missing from board columns')


def _update_run(run_id: int, **fields) -> None:
    from kanban_webui import agent_api as agent

    conn = agent.connect(board='default')
    try:
        assignments = ', '.join(f'{key} = ?' for key in fields)
        with agent.write_txn(conn):
            conn.execute(
                f'UPDATE task_runs SET {assignments} WHERE id = ?',
                [*fields.values(), run_id],
            )
    finally:
        conn.close()


def _copy_run(task_id: str, **overrides) -> int:
    from kanban_webui import agent_api as agent

    conn = agent.connect(board='default')
    try:
        row = conn.execute(
            'SELECT * FROM task_runs WHERE task_id = ? ORDER BY id ASC LIMIT 1',
            (task_id,),
        ).fetchone()
        assert row is not None
        data = dict(row)
        data.pop('id', None)
        unknown = set(overrides) - set(data)
        assert not unknown, unknown
        data.update(overrides)
        columns = list(data)
        with agent.write_txn(conn):
            cursor = conn.execute(
                f"INSERT INTO task_runs ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                [data[column] for column in columns],
            )
            return int(cursor.lastrowid)
    finally:
        conn.close()


def _set_task_started_at(task_id: str, started_at: int) -> None:
    from kanban_webui import agent_api as agent

    conn = agent.connect(board='default')
    try:
        with agent.write_txn(conn):
            conn.execute('UPDATE tasks SET started_at = ? WHERE id = ?', (started_at, task_id))
    finally:
        conn.close()


def test_board_crud_switch_and_metadata(client):
    r = client.post('/api/boards', json={
        'slug': 'project-alpha',
        'name': 'Project Alpha',
        'description': 'Readable project board',
        'icon': '🚀',
        'color': '#0d74ce',
        'switch': True,
    })
    assert r.status_code == 200, r.text
    assert r.json()['current'] == 'project-alpha'

    boards = client.get('/api/boards').json()
    slugs = [b['slug'] for b in boards['boards']]
    assert 'default' in slugs and 'project-alpha' in slugs

    detail = client.get('/api/boards/project-alpha').json()['board']
    assert detail['name'] == 'Project Alpha'
    assert detail['is_current'] is True

    patched = client.patch('/api/boards/project-alpha', json={'name': 'Alpha Ops'}).json()['board']
    assert patched['name'] == 'Alpha Ops'

    switched = client.post('/api/boards/default/switch').json()
    assert switched['current'] == 'default'

    deleted = client.delete('/api/boards/project-alpha').json()['result']
    assert deleted['action'] == 'archived'


def test_board_view_accepts_empty_frontend_filters(client):
    created = client.post('/api/tasks', json={'title': 'Visible task', 'assignee': 'dev'})
    assert created.status_code == 200, created.text

    response = client.get(
        '/api/board',
        params={
            'board': 'default',
            'include_archived': 'false',
            'q': '',
            'assignee': '',
        },
    )
    assert response.status_code == 200, response.text
    assert any(task['title'] == 'Visible task' for task in response.json()['tasks'])


def test_board_table_and_task_routes_return_task_data(client):
    created = client.post(
        "/api/tasks",
        json={"title": "Board adapter task", "body": "Visible on the board"},
    )
    assert created.status_code == 200, created.text
    task_id = created.json()["task"]["id"]

    board = client.get("/api/board")
    assert board.status_code == 200, board.text
    board_body = board.json()
    assert board_body["board"]
    assert any(item["id"] == task_id for item in board_body["tasks"])
    assert "stats" in board_body

    table = client.get("/api/board/table", params={"q": "Board adapter"})
    assert table.status_code == 200, table.text
    table_body = table.json()
    assert table_body["rows"]
    assert any(row["id"] == task_id for row in table_body["rows"])
    assert table_body["stats"]

    unfiltered = client.get("/api/board/table")
    assert unfiltered.status_code == 200, unfiltered.text
    assert any(row["id"] == task_id for row in unfiltered.json()["rows"])

    detail = client.get(f"/api/tasks/{task_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["task"]["id"] == task_id
    assert detail.json()["task"]["title"] == "Board adapter task"

    claim = client.post(f"/api/tasks/{task_id}/claim", json={"claimer": "board-smoke"})
    assert claim.status_code == 200, claim.text

    runs = client.get(f"/api/tasks/{task_id}/runs")
    assert runs.status_code == 200, runs.text
    runs_body = runs.json()
    assert runs_body["runs"]
    assert runs_body["active_run"]["ended_at"] is None
    assert runs_body["active_run"]["task_id"] == task_id

    ops = client.get("/api/ops/summary")
    assert ops.status_code == 200, ops.text
    ops_body = ops.json()
    assert ops_body["summary"]["running"] >= 1
    assert any(item["task"]["id"] == task_id for item in ops_body["running"])

    done = client.post(f"/api/tasks/{task_id}/complete", json={"summary": "finished"})
    assert done.status_code == 200, done.text
    closed = client.get(f"/api/tasks/{task_id}/runs")
    assert closed.status_code == 200, closed.text
    assert closed.json()["runs"]
    assert closed.json()["active_run"] is None


def test_running_card_exposes_elapsed_time_and_other_cards_do_not(client):
    queued = client.post('/api/tasks', json={'title': 'Queued card', 'status': 'todo'})
    assert queued.status_code == 200, queued.text
    queued_id = queued.json()['task']['id']

    running = client.post('/api/tasks', json={'title': 'Running card', 'status': 'ready'})
    assert running.status_code == 200, running.text
    running_id = running.json()['task']['id']
    claim = client.post(f'/api/tasks/{running_id}/claim', json={'claimer': 'elapsed-test'})
    assert claim.status_code == 200, claim.text
    claimed_run_id = claim.json()['run']['id']

    finished = client.post('/api/tasks', json={'title': 'Finished card', 'status': 'ready'})
    assert finished.status_code == 200, finished.text
    finished_id = finished.json()['task']['id']
    finished_claim = client.post(f'/api/tasks/{finished_id}/claim', json={'claimer': 'elapsed-test'})
    assert finished_claim.status_code == 200, finished_claim.text
    done = client.post(f'/api/tasks/{finished_id}/complete', json={'summary': 'finished'})
    assert done.status_code == 200, done.text

    now = int(time.time())
    older_open = now - 400
    active_start = now - 90
    closed_start = now - 10
    task_started_at = now - 5000
    _update_run(claimed_run_id, started_at=older_open, ended_at=None, status='running')
    _copy_run(running_id, started_at=active_start, ended_at=None, status='running', outcome=None)
    _copy_run(running_id, started_at=closed_start, ended_at=now - 5, status='done', outcome='completed')
    _set_task_started_at(running_id, task_started_at)

    board = client.get('/api/board')
    assert board.status_code == 200, board.text
    body = board.json()
    running_card = _card_by_id(body, running_id)
    queued_card = _card_by_id(body, queued_id)
    done_card = _card_by_id(body, finished_id)

    active = client.get(f'/api/tasks/{running_id}/runs').json()['active_run']
    assert active['ended_at'] is None
    assert active['started_at'] == active_start
    assert running_card['status'] == 'running'
    assert running_card['running_started_at'] == active['started_at']
    assert running_card['running_started_at'] != task_started_at
    assert running_card['running_started_at'] != older_open
    elapsed = running_card['running_elapsed_seconds']
    assert isinstance(elapsed, int)
    assert abs(elapsed - (int(time.time()) - active_start)) <= 2

    for card in (queued_card, done_card):
        assert card['status'] != 'running'
        assert 'running_elapsed_seconds' not in card
        assert 'running_started_at' not in card
