from __future__ import annotations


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
