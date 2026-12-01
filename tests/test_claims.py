from models.db_models import Claim, Policy, User
from utils.security import create_access_token, hash_password


def switch_user(client, user):
    token = create_access_token({"sub": str(user.user_id)})
    client.headers.update({"Authorization": f"Bearer {token}"})


def test_create_claim_success(authenticated_client, db_session, monkeypatch):
    # Prevent an actual notification from being sent.
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    # Create a policy in the test database.
    policy = Policy(
        policy_number="TEST1001",
        policy_type="Motor",
    )

    db_session.add(policy)
    db_session.flush()

    payload = {
        "policy_number": "TEST1001",
        "claim_amount": "50000",
        "priority": "High",
        "description": "Vehicle accident damage",
    }

    response = authenticated_client.post("/api/v1/claims", json=payload)

    assert response.status_code == 201

    response_data = response.json()

    assert response_data["claim_id"] == 1
    assert response_data["claim_type"] == "Motor"
    assert float(response_data["claim_amount"]) == 50000.0
    assert response_data["status"] == "Submitted"
    assert response_data["priority"] == "High"
    assert response_data["description"] == "Vehicle accident damage"


def test_create_claim_with_unknown_policy(authenticated_client, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    payload = {
        "policy_number": "UNKNOWN1",
        "claim_amount": "50000",
        "priority": "Medium",
        "description": "Test claim",
    }

    response = authenticated_client.post("/api/v1/claims", json=payload)

    assert response.status_code == 404
    assert response.json()["detail"] == "Policy not found"


def test_get_all_claims(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="TEST2001",
        policy_type="Motor",
    )
    db_session.add(policy)
    db_session.flush()

    response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "TEST2001",
            "claim_amount": "25000",
            "priority": "Medium",
            "description": "Test vehicle damage",
        },
    )

    assert response.status_code == 201
    claim_id = response.json()["claim_id"]
    response = authenticated_client.get("/api/v1/claims")

    assert response.status_code == 200
    response_data = response.json()

    assert response_data["total"] == 1
    assert len(response_data["items"]) == 1
    assert response_data["items"][0]["claim_id"] == claim_id


def test_get_claim_by_id(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="TEST2002",
        policy_type="Health",
    )
    db_session.add(policy)
    db_session.flush()

    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "TEST2002",
            "claim_amount": "15000",
            "priority": "Low",
            "description": "Medical expense",
        },
    )

    assert create_response.status_code == 201
    claim_id = create_response.json()["claim_id"]

    response = authenticated_client.get(f"/api/v1/claims/{claim_id}")

    assert response.status_code == 200
    response_data = response.json()["data"]

    assert response_data["claim_id"] == claim_id
    assert response_data["claim_type"] == "Health"


def test_get_nonexistent_claim(authenticated_client):
    response = authenticated_client.get("/api/v1/claims/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Claim with ID 999 not found"


def test_update_claim(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="TEST3001",
        policy_type="Motor",
    )
    db_session.add(policy)
    db_session.flush()

    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "TEST3001",
            "claim_amount": "20000",
            "priority": "Low",
            "description": "Original description",
        },
    )

    claim_id = create_response.json()["claim_id"]

    update_response = authenticated_client.put(
        f"/api/v1/claims/{claim_id}",
        json={
            "policy_number": "TEST3001",
            "status": "Submitted",
            "priority": "High",
            "claim_amount": "35000",
            "description": "Updated description",
        },
    )

    assert update_response.status_code == 200
    assert float(update_response.json()["data"]["claim_amount"]) == 35000.0
    assert update_response.json()["data"]["priority"] == "High"
    assert update_response.json()["data"]["description"] == "Updated description"


def test_patch_claim(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="TEST3002",
        policy_type="Health",
    )
    db_session.add(policy)
    db_session.flush()

    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "TEST3002",
            "claim_amount": "10000",
            "priority": "Medium",
            "description": "Original description",
        },
    )

    claim_id = create_response.json()["claim_id"]

    response = authenticated_client.patch(
        f"/api/v1/claims/{claim_id}",
        json={"claim_amount": "15000"},
    )

    assert response.status_code == 200
    assert float(response.json()["data"]["claim_amount"]) == 15000.0
    assert response.json()["data"]["priority"] == "Medium"


def test_delete_claim(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="TEST4001",
        policy_type="Property",
    )
    db_session.add(policy)
    db_session.flush()

    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "TEST4001",
            "claim_amount": "30000",
            "priority": "Medium",
            "description": "Property damage",
        },
    )

    claim_id = create_response.json()["claim_id"]

    # Delete the claim.
    delete_response = authenticated_client.delete(f"/api/v1/claims/{claim_id}")

    assert delete_response.status_code == 204

    # Verify the claim no longer exists.
    get_response = authenticated_client.get(f"/api/v1/claims/{claim_id}")

    assert get_response.status_code == 404


def test_claimant_cannot_access_another_users_claim(
    authenticated_client,
    db_session,
    monkeypatch,
):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    # Create another claimant.
    second_user = User(
        name="Second Claimant",
        email="secondclaimant@test.com",
        phone_number="9876543217",
        role="claimant",
        password_hash=hash_password("TestPassword123"),
    )

    db_session.add(second_user)
    db_session.flush()

    # Create a policy.
    policy = Policy(
        policy_number="BOLA1001",
        policy_type="Motor",
    )

    db_session.add(policy)
    db_session.flush()

    # Claimant A creates a claim.
    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "BOLA1001",
            "claim_amount": "25000",
            "priority": "Medium",
            "description": "Claim owned by first claimant",
        },
    )

    assert create_response.status_code == 201

    claim_id = create_response.json()["claim_id"]

    # Switch authentication to Claimant B.
    switch_user(authenticated_client, second_user)

    # Claimant B must not access Claimant A's claim.
    response = authenticated_client.get(f"/api/v1/claims/{claim_id}")

    assert response.status_code == 404


def test_claimant_cannot_update_another_users_claim(
    authenticated_client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    second_user = User(
        name="Second Claimant",
        email="secondclaimant@test.com",
        phone_number="9876543212",
        role="claimant",
        password_hash=hash_password("TestPassword123"),
    )
    db_session.add(second_user)
    db_session.flush()

    policy = Policy(policy_number="BOLA1002", policy_type="Motor")
    db_session.add(policy)
    db_session.flush()

    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "BOLA1002",
            "claim_amount": "50000",
            "priority": "High",
            "description": "Vehicle accident damage",
        },
    )
    assert create_response.status_code == 201

    claim_id = create_response.json()["claim_id"]

    second_token = create_access_token({"sub": str(second_user.user_id)})

    response = authenticated_client.put(
        f"/api/v1/claims/{claim_id}",
        json={
            "policy_number": "BOLA1002",
            "status": "Submitted",
            "priority": "High",
            "claim_amount": "50000",
            "description": "Unauthorized update",
        },
        headers={"Authorization": f"Bearer {second_token}"},
    )

    assert response.status_code == 404


def test_claimant_cannot_patch_another_users_claim(
    authenticated_client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    # Create a second claimant
    second_user = User(
        name="Second Claimant",
        email="secondclaimant@test.com",
        phone_number="9876543212",
        role="claimant",
        password_hash=hash_password("TestPassword123"),
    )
    db_session.add(second_user)
    db_session.flush()

    # Create a policy
    policy = Policy(policy_number="BOLA1003", policy_type="Motor")
    db_session.add(policy)
    db_session.flush()

    # First claimant creates a claim
    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "BOLA1003",
            "claim_amount": "50000",
            "priority": "High",
            "description": "Vehicle accident damage",
        },
    )
    assert create_response.status_code == 201

    claim_id = create_response.json()["claim_id"]

    # Generate the second claimant's access token
    second_token = create_access_token({"sub": str(second_user.user_id)})

    # Second claimant attempts to update the first claimant's claim
    response = authenticated_client.patch(
        f"/api/v1/claims/{claim_id}",
        json={
            "description": "Unauthorized partial update",
        },
        headers={"Authorization": f"Bearer {second_token}"},
    )

    assert response.status_code == 404


def test_claimant_cannot_delete_another_users_claim(
    authenticated_client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    # Create a second claimant
    second_user = User(
        name="Second Claimant",
        email="secondclaimant@test.com",
        phone_number="9876543212",
        role="claimant",
        password_hash=hash_password("TestPassword123"),
    )
    db_session.add(second_user)
    db_session.flush()

    # Create a policy
    policy = Policy(policy_number="BOLA1004", policy_type="Motor")
    db_session.add(policy)
    db_session.flush()

    # First claimant creates a claim
    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "BOLA1004",
            "claim_amount": "50000",
            "priority": "High",
            "description": "Vehicle accident damage",
        },
    )
    assert create_response.status_code == 201

    claim_id = create_response.json()["claim_id"]

    # Generate the second claimant's access token
    second_token = create_access_token({"sub": str(second_user.user_id)})

    # Second claimant attempts to delete the first claimant's claim
    response = authenticated_client.delete(
        f"/api/v1/claims/{claim_id}",
        headers={"Authorization": f"Bearer {second_token}"},
    )

    assert response.status_code == 404

    # Verify the original claim still exists
    original_claim = db_session.query(Claim).filter(Claim.claim_id == claim_id).first()

    assert original_claim is not None


def test_claim_policy_cannot_be_changed(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    original_policy = Policy(
        policy_number="TEST5001",
        policy_type="Motor",
    )
    another_policy = Policy(
        policy_number="TEST5002",
        policy_type="Health",
    )

    db_session.add_all([original_policy, another_policy])
    db_session.flush()

    create_response = authenticated_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "TEST5001",
            "claim_amount": "20000",
            "priority": "Medium",
            "description": "Original claim",
        },
    )

    assert create_response.status_code == 201
    claim_id = create_response.json()["claim_id"]

    update_response = authenticated_client.put(
        f"/api/v1/claims/{claim_id}",
        json={
            "policy_number": "TEST5002",
            "status": "Submitted",
            "priority": "High",
            "claim_amount": "25000",
            "description": "Updated claim",
        },
    )

    assert update_response.status_code == 400
    assert update_response.json()["detail"] == (
        "Claim policy cannot be changed after creation"
    )

    db_session.refresh(original_policy)
    claim = db_session.query(Claim).filter_by(claim_id=claim_id).first()

    assert claim.policy_id == original_policy.policy_id
    assert claim.claim_type == "Motor"


def test_filter_claims_by_claim_type(authenticated_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    motor_policy = Policy(
        policy_number="FILT1001",
        policy_type="Motor",
    )
    health_policy = Policy(
        policy_number="FILT1002",
        policy_type="Health",
    )

    db_session.add_all([motor_policy, health_policy])
    db_session.flush()

    for policy_number, amount in [
        ("FILT1001", "20000"),
        ("FILT1002", "30000"),
    ]:
        response = authenticated_client.post(
            "/api/v1/claims",
            json={
                "policy_number": policy_number,
                "claim_amount": amount,
                "priority": "Medium",
                "description": "Filter test claim",
            },
        )
        assert response.status_code == 201

    response = authenticated_client.get(
        "/api/v1/claims",
        params={"claim_type": "Motor"},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 1
    assert all(item["claim_type"] == "Motor" for item in data["items"])


def test_filter_claims_by_status_and_priority(admin_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="FILT2001",
        policy_type="Motor",
    )
    db_session.add(policy)
    db_session.flush()

    create_response = admin_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "FILT2001",
            "claim_amount": "25000",
            "priority": "High",
            "description": "High priority test claim",
        },
    )

    assert create_response.status_code == 201
    claim_id = create_response.json()["claim_id"]

    update_response = admin_client.put(
        f"/api/v1/claims/{claim_id}",
        json={
            "policy_number": "FILT2001",
            "status": "Under Review",
            "priority": "High",
            "claim_amount": "25000",
            "description": "High priority test claim",
        },
    )

    assert update_response.status_code == 200

    response = admin_client.get(
        "/api/v1/claims",
        params={
            "status": "Under Review",
            "priority": "High",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 1
    assert data["items"][0]["status"] == "Under Review"
    assert data["items"][0]["priority"] == "High"


def test_search_claims_with_filters(admin_client, db_session, monkeypatch):
    monkeypatch.setattr(
        "routers.claims.check_token_bucket",
        lambda client_ip: (True, 10, 0),
    )
    monkeypatch.setattr(
        "routers.claims.send_claim_notification.delay",
        lambda *args, **kwargs: None,
    )

    policy = Policy(
        policy_number="FILT3001",
        policy_type="Health",
    )
    db_session.add(policy)
    db_session.flush()

    create_response = admin_client.post(
        "/api/v1/claims",
        json={
            "policy_number": "FILT3001",
            "claim_amount": "15000",
            "priority": "Low",
            "description": "Search filter test",
        },
    )

    assert create_response.status_code == 201
    claim_id = create_response.json()["claim_id"]

    update_response = admin_client.put(
        f"/api/v1/claims/{claim_id}",
        json={
            "policy_number": "FILT3001",
            "status": "Under Review",
            "priority": "Low",
            "claim_amount": "15000",
            "description": "Search filter test",
        },
    )

    assert update_response.status_code == 200

    response = admin_client.get(
        "/api/v1/claims/search",
        params={
            "q": "Health",
            "status": "Under Review",
            "priority": "Low",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 1
    assert data["items"][0]["claim_type"] == "Health"
    assert data["items"][0]["status"] == "Under Review"
    assert data["items"][0]["priority"] == "Low"
