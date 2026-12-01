# Performance and Scalability Notes

## 1. N+1 Query Optimization

Tested `Claim` and `Policy` relationship loading using 20 claims.

| Approach | SQL Queries |
|---|---:|
| Lazy loading | 21 |
| Eager loading (`selectinload`) | 2 |

**Result:** Reduced database queries from 21 to 2 using eager loading.

## 2. Database Query Analysis

Used PostgreSQL `EXPLAIN ANALYZE`:

```sql
SELECT claim_id, user_id, policy_id, created_at
FROM claims
WHERE user_id = 2
ORDER BY claim_id
LIMIT 10;
```

**Findings:**
- Existing index: `ix_claims_user_id`
- Rows returned: 4
- Shared buffer hits: 5
- Planning time: 0.513 ms
- Execution time: 0.117 ms
- No additional index required for the current dataset.

## 3. SQLAlchemy Connection Pooling

Configured in `database.py`:

```python
engine = create_engine(
    DATABASE_URL,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_recycle=1800,
    pool_pre_ping=True,
)
```

- Gunicorn workers: 4
- Pool size per worker: 5
- Maximum overflow: 10
- Maximum theoretical connections: 60
- Database sessions are created per request and closed using `finally: db.close()`.

## 4. Locust Load Testing

Tested with 50 concurrent users, a spawn rate of 10 users/second, and a duration of 2 minutes.

### Single-endpoint test

| Metric | Result |
|---|---:|
| Requests | 2,964 |
| Failures | 0 |
| Average response | 11.47 ms |
| P95 | 15 ms |
| P99 | 24 ms |
| Throughput | 25.2 requests/sec |

### Multi-endpoint test

| Endpoint | Requests | Failures | Average | P95 |
|---|---:|---:|---:|---:|
| GET /api/v1/claims | 1,837 | 0 | 11.55 ms | 15 ms |
| GET /api/v1/claims/{claim_id} | 1,110 | 0 | 11.76 ms | 15 ms |
| **Total** | **2,947** | **0** | **11.63 ms** | **15 ms** |

### Rate-limit test

The search endpoint returned HTTP 429 when its configured rate limit was exceeded. This confirmed that rate limiting is enforced.

### Keep-alive optimization

Increased Gunicorn keep-alive from 2 to 10 seconds and verified the configuration. The subsequent load test completed without failures.

## 5. Stateless Architecture

| Component | Storage |
|---|---|
| Claims and policies | PostgreSQL |
| Claims cache | Redis |
| Token blocklist | Redis |
| Rate limiting | Redis |
| Idempotency keys | Redis |
| Database sessions | SQLAlchemy |

- Shared state is stored in PostgreSQL and Redis.
- Database sessions are managed per request.
- No application-specific session state depends on an individual Gunicorn worker.
- Any worker can independently process incoming requests.

## 6. Conclusion

Completed performance and scalability improvements:

- Identified and optimized N+1 queries.
- Analyzed database queries using `EXPLAIN ANALYZE`.
- Configured SQLAlchemy connection pooling.
- Tested API performance using Locust.
- Verified stateless architecture with PostgreSQL and Redis.

**Final multi-endpoint result:** 2,947 requests, zero failures, and 11.63 ms average response time.