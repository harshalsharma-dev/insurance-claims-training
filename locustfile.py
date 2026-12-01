import os

from locust import HttpUser, between, task


class InsuranceClaimsUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        token = os.getenv("LOCUST_ACCESS_TOKEN")

        if not token:
            raise RuntimeError(
                "Please set the LOCUST_ACCESS_TOKEN environment variable."
            )

        self.client.headers.update({"Authorization": f"Bearer {token}"})

    def make_request(self, endpoint, name):
        with self.client.get(
            endpoint,
            name=name,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                error_details = (
                    response.error
                    or response.text[:200]
                    or "No response details available"
                )

                response.failure(f"HTTP {response.status_code} - {error_details}")
            else:
                response.success()

    @task(5)
    def get_claims(self):
        self.make_request(
            "/api/v1/claims?skip=0&limit=10",
            "/api/v1/claims",
        )

    @task(3)
    def get_claim_by_id(self):
        self.make_request(
            "/api/v1/claims/1",
            "/api/v1/claims/{claim_id}",
        )
