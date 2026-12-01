from sqlalchemy import event
from sqlalchemy.orm import selectinload

from models.db_models import Claim, Policy, User


def measure_policy_queries(db_session, eager_loading=False):
    """Count SQL queries required to retrieve claims and their policies."""

    query_count = []

    connection = db_session.connection()

    def count_query(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        query_count.append(statement)

    event.listen(connection, "before_cursor_execute", count_query)

    try:
        query = db_session.query(Claim)

        if eager_loading:
            query = query.options(selectinload(Claim.policy))

        claims = query.order_by(Claim.claim_id).all()

        # Access each claim's policy.
        policy_types = [claim.policy.policy_type for claim in claims]

    finally:
        event.remove(connection, "before_cursor_execute", count_query)

    return len(query_count), policy_types


def test_n_plus_one_and_eager_loading(db_session):
    """Demonstrate N+1 queries and verify the eager-loading improvement."""

    user = User(
        name="Performance Test User",
        email="performance@test.com",
        role="claimant",
        password_hash="test-hash",
    )

    db_session.add(user)
    db_session.flush()

    # Create 20 distinct policies and 20 associated claims.
    for number in range(20):
        policy = Policy(
            policy_number=f"PERF{number:04d}",
            policy_type="Motor",
        )

        db_session.add(policy)
        db_session.flush()

        claim = Claim(
            user_id=user.user_id,
            policy_id=policy.policy_id,
            claim_type="Motor",
            claim_amount=10000,
            status="Submitted",
            priority="Medium",
        )

        db_session.add(claim)

    db_session.flush()

    # Clear the identity map so relationships must be loaded from the DB.
    db_session.expunge_all()

    # Measure lazy loading.
    lazy_count, lazy_results = measure_policy_queries(db_session)

    # Clear loaded objects before the eager-loading measurement.
    db_session.expunge_all()

    # Measure selectinload.
    eager_count, eager_results = measure_policy_queries(
        db_session,
        eager_loading=True,
    )

    print(f"Lazy loading queries: {lazy_count}")
    print(f"Eager loading queries: {eager_count}")

    assert len(lazy_results) == 20
    assert len(eager_results) == 20

    assert lazy_count == 21
    assert eager_count == 2
