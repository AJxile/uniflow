"""Load test: many students using Equipment and admins opening Analytics, all
through the gateway. Run with: bash tests/load/run.sh

Tokens come from the STUDENT_TOKENS (comma-separated) and ADMIN_TOKEN variables.
"""

import itertools
import os

from locust import HttpUser, between, events, task

STUDENT_TOKENS = itertools.cycle(os.environ["STUDENT_TOKENS"].split(","))
ADMIN_TOKEN = os.environ["ADMIN_TOKEN"]
item = {}


@events.test_start.add_listener
def add_item(environment, **_):
    """One item with plenty of stock, so borrowing only fails if something is wrong."""
    import requests

    response = requests.post(
        environment.host + "/api/equipment",
        json={"name": "Load test laptop", "category": "laptop", "total_quantity": 100000},
        headers={"Authorization": "Bearer " + ADMIN_TOKEN},
        timeout=10,
    )
    response.raise_for_status()
    item["id"] = response.json()["equipment_id"]


class Student(HttpUser):
    weight = 9
    wait_time = between(0.5, 2)

    def on_start(self):
        self.client.headers["Authorization"] = "Bearer " + next(STUDENT_TOKENS)

    @task(5)
    def see_equipment(self):
        self.client.get("/api/equipment")

    @task(2)
    def see_my_loans(self):
        self.client.get("/api/loans/me")

    @task(2)
    def borrow_and_return(self):
        response = self.client.post("/api/loans", json={"equipment_id": item["id"]})
        if response.status_code == 201:
            loan = response.json()["loan_id"]
            self.client.post(f"/api/loans/{loan}/return", name="/api/loans/{loan_id}/return")


class Admin(HttpUser):
    weight = 1
    wait_time = between(2, 5)

    def on_start(self):
        self.client.headers["Authorization"] = "Bearer " + ADMIN_TOKEN

    @task
    def statistics(self):
        self.client.get("/api/analytics/overview")
