"""Task definitions for SRE Incident Response Environment."""

AVAILABLE_TOOLS = [
    "query_logs", "check_metrics", "describe_service", "restart_service",
    "rollback_deploy", "scale_service", "run_diagnostic", "check_deployments",
    "analyze_memory", "write_postmortem", "escalate",
]


def build_services_base():
    return {
        "api-gateway": {"name": "api-gateway", "type": "web", "port": 8080, "replicas": 3, "status": "healthy", "cpu_usage": 45.0, "memory_usage": 60.0, "error_rate": 0.1, "latency_ms": 12.0, "depends_on": ["auth-service", "user-db", "cache-service"]},
        "auth-service": {"name": "auth-service", "type": "service", "port": 8081, "replicas": 2, "status": "healthy", "cpu_usage": 30.0, "memory_usage": 40.0, "error_rate": 0.0, "latency_ms": 8.0, "depends_on": ["user-db", "cache-service"]},
        "user-db": {"name": "user-db", "type": "database", "port": 5432, "replicas": 1, "status": "healthy", "cpu_usage": 55.0, "memory_usage": 70.0, "error_rate": 0.0, "latency_ms": 3.0, "depends_on": []},
        "cache-service": {"name": "cache-service", "type": "cache", "port": 6379, "replicas": 2, "status": "healthy", "cpu_usage": 20.0, "memory_usage": 35.0, "error_rate": 0.0, "latency_ms": 1.0, "depends_on": []},
        "worker-queue": {"name": "worker-queue", "type": "queue", "port": 5672, "replicas": 2, "status": "healthy", "cpu_usage": 25.0, "memory_usage": 45.0, "error_rate": 0.0, "latency_ms": 5.0, "depends_on": ["user-db"]},
        "ml-service": {"name": "ml-service", "type": "compute", "port": 9090, "replicas": 2, "status": "healthy", "cpu_usage": 65.0, "memory_usage": 55.0, "error_rate": 0.0, "latency_ms": 45.0, "depends_on": ["user-db", "cache-service"]},
    }


# Task 1: Easy - API Server Outage
TASK_1 = {
    "id": "task_1", "title": "API Server Outage", "difficulty": "easy",
    "description": "The API gateway is returning HTTP 500 errors. Investigate, identify the root cause, and restore service.",
    "scenario": "A bad configuration was deployed to api-gateway 15 minutes ago with an invalid database connection string.",
    "services_involved": ["api-gateway", "auth-service", "user-db"],
    "max_steps": 20,
    "initial_alerts": [
        {"severity": "critical", "service": "api-gateway", "message": "HTTP 500 error rate >50%", "timestamp": "2026-04-07T14:45:00Z"},
        {"severity": "warning", "service": "api-gateway", "message": "Health check failures on 2/3 replicas", "timestamp": "2026-04-07T14:42:00Z"},
    ],
    "initial_overrides": {"api-gateway": {"status": "critical", "error_rate": 52.3, "latency_ms": 4500.0, "cpu_usage": 12.0}},
    "key_insights": {
        "logs_show_errors": {"description": "Logs reveal DB connection errors", "reward": 0.10},
        "metrics_confirm_spike": {"description": "Error rate >50%", "reward": 0.05},
        "deployment_found": {"description": "Recent deploy identified", "reward": 0.15},
        "bad_deploy_config_issue": {"description": "Invalid DB connection string", "reward": 0.10},
    },
    "critical_actions": {
        "rollback_api_gateway": {"description": "Rolled back api-gateway", "reward": 0.40, "resolves": True},
        "restart_api_gateway": {"description": "Restarted api-gateway", "reward": 0.10, "resolves": False},
    },
    "log_data": {
        "api-gateway": {
            "ERROR": ["[14:35:12] ERROR: Connection refused to postgres://db-host:5432/users_v2 - database does not exist", "[14:35:14] ERROR: 500 on GET /api/users - connection pool exhausted", "[14:37:22] ERROR: Retry 3/3 failed for DB connection"],
            "WARN": ["[14:30:01] WARN: New config loaded from deploy rev-a3f8c2d", "[14:30:02] WARN: DB string changed: users -> users_v2"],
            "INFO": ["[14:29:55] INFO: Deploy rev-a3f8c2d starting", "[14:30:05] INFO: 3/3 replicas updated"],
        },
        "auth-service": {"ERROR": [], "WARN": ["[14:36:00] WARN: Upstream api-gateway errors"], "INFO": []},
        "user-db": {"ERROR": [], "WARN": [], "INFO": ["[14:30:00] INFO: Database 'users' healthy, 23 connections"]},
    },
    "metric_data": {
        "api-gateway": {"cpu": "12%", "memory": "60%", "latency": "4500ms", "error_rate": "52.3%", "connections": "0 active"},
        "auth-service": {"cpu": "30%", "memory": "40%", "latency": "8ms", "error_rate": "0.1%", "connections": "15"},
        "user-db": {"cpu": "55%", "memory": "70%", "latency": "3ms", "error_rate": "0%", "connections": "23"},
    },
    "deployment_data": {
        "api-gateway": "Deploy rev-a3f8c2d 15min ago | Changes: DB config migrated to users_v2 | Previous: rev-b1e7f4a (stable 14d)",
        "auth-service": "Last deploy: 3 days ago - stable",
        "user-db": "Running v15.2 - stable 30 days",
    },
}

# Task 2: Medium - Cascading Failure
TASK_2 = {
    "id": "task_2", "title": "Cascading Database Failure", "difficulty": "medium",
    "description": "Multiple services experiencing timeouts. Identify root cause of the cascade.",
    "scenario": "user-db connection pool exhausted by worker-queue long query, cascading to auth-service and api-gateway.",
    "services_involved": ["api-gateway", "auth-service", "user-db", "cache-service", "worker-queue"],
    "max_steps": 30,
    "initial_alerts": [
        {"severity": "critical", "service": "api-gateway", "message": "502 errors >30%", "timestamp": "2026-04-07T10:15:00Z"},
        {"severity": "critical", "service": "auth-service", "message": "Timeout rate >40%", "timestamp": "2026-04-07T10:12:00Z"},
        {"severity": "warning", "service": "user-db", "message": "Connection pool at 100%", "timestamp": "2026-04-07T10:10:00Z"},
        {"severity": "warning", "service": "worker-queue", "message": "Job latency >10x", "timestamp": "2026-04-07T10:08:00Z"},
    ],
    "initial_overrides": {
        "api-gateway": {"status": "degraded", "error_rate": 31.5, "latency_ms": 8200.0},
        "auth-service": {"status": "degraded", "error_rate": 42.0, "latency_ms": 12000.0, "cpu_usage": 85.0},
        "user-db": {"status": "warning", "cpu_usage": 95.0, "memory_usage": 88.0, "latency_ms": 850.0},
        "worker-queue": {"status": "degraded", "latency_ms": 2500.0, "cpu_usage": 70.0},
    },
    "key_insights": {
        "api_gateway_502s": {"description": "502s from upstream auth-service", "reward": 0.05},
        "auth_service_timeouts": {"description": "auth-service DB query timeouts", "reward": 0.05},
        "db_pool_exhausted": {"description": "user-db pool 100% - root cause", "reward": 0.15},
        "worker_long_query": {"description": "worker-queue holding 80 connections", "reward": 0.15},
        "cascade_understood": {"description": "Full cascade chain identified", "reward": 0.10},
    },
    "critical_actions": {
        "restart_worker_queue": {"description": "Kill long queries", "reward": 0.20, "resolves": False},
        "scale_user_db": {"description": "Increase pool/replicas", "reward": 0.15, "resolves": True},
        "restart_auth_service": {"description": "Clear stuck connections", "reward": 0.10, "resolves": False},
    },
    "log_data": {
        "api-gateway": {"ERROR": ["[10:12:33] ERROR: 502 - auth-service timeout after 30s", "[10:13:01] ERROR: Circuit breaker OPEN for auth-service"], "WARN": [], "INFO": []},
        "auth-service": {"ERROR": ["[10:10:15] ERROR: DB query timeout 30000ms", "[10:10:45] ERROR: Pool wait timeout - no connections from user-db"], "WARN": [], "INFO": []},
        "user-db": {"ERROR": ["[10:08:00] ERROR: Pool exhausted (100/100)"], "WARN": ["[10:05:00] WARN: Long query 340s by worker-queue", "[10:07:00] WARN: 80 connections held by worker-queue PID 4521"], "INFO": []},
        "worker-queue": {"ERROR": ["[10:08:00] ERROR: Job running 340s (timeout: 300s)"], "WARN": ["[10:05:00] WARN: Holding 80 DB connections"], "INFO": []},
        "cache-service": {"ERROR": [], "WARN": [], "INFO": ["Operating normally"]},
    },
    "metric_data": {
        "api-gateway": {"cpu": "35%", "memory": "55%", "latency": "8200ms", "error_rate": "31.5%", "connections": "CIRCUIT_OPEN"},
        "auth-service": {"cpu": "85%", "memory": "72%", "latency": "12000ms", "error_rate": "42%", "connections": "0 available, 15 waiting"},
        "user-db": {"cpu": "95%", "memory": "88%", "latency": "850ms", "error_rate": "0%", "connections": "100/100 (80 by worker-queue)"},
        "worker-queue": {"cpu": "70%", "memory": "60%", "latency": "2500ms", "error_rate": "5%", "connections": "holding 80"},
        "cache-service": {"cpu": "20%", "memory": "35%", "latency": "1ms", "error_rate": "0%", "connections": "stable"},
    },
    "deployment_data": {
        "api-gateway": "No recent deploys", "auth-service": "No recent deploys",
        "user-db": "No recent deploys", "worker-queue": "No recent deploys. Daily cron at 09:55 UTC",
        "cache-service": "No recent deploys",
    },
}

# Task 3: Hard - Memory Leak + Traffic Spike
TASK_3 = {
    "id": "task_3", "title": "Memory Leak Under Traffic Spike", "difficulty": "hard",
    "description": "Multiple alerts firing. Traffic spike AND ml-service OOM. Find the REAL root cause.",
    "scenario": "ml-service memory leak from deploy 2 days ago. Traffic spike is legitimate (marketing) - NOT root cause.",
    "services_involved": ["api-gateway", "auth-service", "user-db", "cache-service", "worker-queue", "ml-service"],
    "max_steps": 40,
    "initial_alerts": [
        {"severity": "critical", "service": "ml-service", "message": "OOMKilled 5 times in last hour", "timestamp": "2026-04-07T16:30:00Z"},
        {"severity": "critical", "service": "api-gateway", "message": "Traffic spike: 3x normal", "timestamp": "2026-04-07T16:25:00Z"},
        {"severity": "warning", "service": "ml-service", "message": "Memory >90% all replicas", "timestamp": "2026-04-07T16:20:00Z"},
        {"severity": "warning", "service": "api-gateway", "message": "Latency p99 >2s", "timestamp": "2026-04-07T16:28:00Z"},
        {"severity": "info", "service": "cache-service", "message": "Hit rate dropped to 60%", "timestamp": "2026-04-07T16:27:00Z"},
    ],
    "initial_overrides": {
        "api-gateway": {"status": "warning", "latency_ms": 2200.0, "cpu_usage": 78.0},
        "ml-service": {"status": "critical", "memory_usage": 97.0, "cpu_usage": 92.0, "error_rate": 35.0, "latency_ms": 8500.0},
        "cache-service": {"status": "warning", "cpu_usage": 55.0, "memory_usage": 70.0},
    },
    "key_insights": {
        "ml_oom_kills": {"description": "ml-service OOMKilled", "reward": 0.05},
        "traffic_spike_legit": {"description": "Traffic spike is legitimate - NOT root cause", "reward": 0.10},
        "ml_memory_leak": {"description": "ml-service memory growing linearly ~50MB/hr", "reward": 0.15},
        "ml_bad_deploy": {"description": "Deploy rev-m7k2p1 introduced leak", "reward": 0.10},
        "leak_in_tensor_cache": {"description": "Tensor cache not being freed", "reward": 0.10},
    },
    "critical_actions": {
        "scale_ml_service": {"description": "Scaled for relief", "reward": 0.10, "resolves": False},
        "rollback_ml_service": {"description": "Rolled back to pre-leak version", "reward": 0.25, "resolves": True},
        "write_postmortem": {"description": "Postmortem filed", "reward": 0.10, "resolves": False},
        "restart_ml_only": {"description": "Temp fix", "reward": 0.05, "resolves": False},
    },
    "log_data": {
        "api-gateway": {
            "ERROR": ["[16:28:00] ERROR: Timeout calling ml-service /predict"],
            "WARN": ["[16:25:00] WARN: Traffic 3.2x baseline - campaign SPRING_LAUNCH active"],
            "INFO": ["[16:00:00] INFO: Marketing campaign SPRING_LAUNCH started"],
        },
        "auth-service": {"ERROR": [], "WARN": [], "INFO": ["Operating normally under traffic"]},
        "user-db": {"ERROR": [], "WARN": ["Connections elevated (65/100)"], "INFO": []},
        "ml-service": {
            "ERROR": [
                "[16:30:00] ERROR: OOMKilled (5th time) - 4Gi limit exceeded",
                "[16:25:00] ERROR: Memory at 3.9Gi/4Gi - GC unable to reclaim",
                "[10:00:00] ERROR: OOM issues started since deploy 2 days ago",
            ],
            "WARN": [
                "[16:15:00] WARN: Memory trend: 2.1Gi->2.8Gi->3.4Gi->3.9Gi over 4hrs",
                "[08:00:00] WARN: Memory at 2.1Gi after restart (baseline ~1.2Gi)",
            ],
            "INFO": ["Memory climbing since deploy rev-m7k2p1 two days ago"],
        },
        "cache-service": {"ERROR": [], "WARN": ["Hit rate dropped to 60%"], "INFO": []},
        "worker-queue": {"ERROR": [], "WARN": [], "INFO": ["Normal operation"]},
    },
    "metric_data": {
        "api-gateway": {"cpu": "78%", "memory": "62%", "latency": "2200ms", "error_rate": "8%", "connections": "elevated 3x"},
        "auth-service": {"cpu": "45%", "memory": "50%", "latency": "15ms", "error_rate": "0.2%", "connections": "normal"},
        "user-db": {"cpu": "65%", "memory": "75%", "latency": "5ms", "error_rate": "0%", "connections": "65/100"},
        "ml-service": {"cpu": "92%", "memory": "97% (3.88Gi/4Gi) - LINEAR GROWTH since rev-m7k2p1", "latency": "8500ms", "error_rate": "35%", "connections": "leak in tensor cache"},
        "cache-service": {"cpu": "55%", "memory": "70%", "latency": "2ms", "error_rate": "0%", "connections": "hit rate 60%"},
        "worker-queue": {"cpu": "25%", "memory": "45%", "latency": "5ms", "error_rate": "0%", "connections": "normal"},
    },
    "deployment_data": {
        "api-gateway": "No recent deploys",
        "auth-service": "No recent deploys",
        "user-db": "No recent deploys",
        "ml-service": "Deploy rev-m7k2p1 2 days ago | Changes: new model caching layer | Previous: rev-j5n8q3 (stable 21d) | NOTE: OOM started after this",
        "cache-service": "No recent deploys",
        "worker-queue": "No recent deploys",
    },
    "memory_analysis": {
        "ml-service": "MEMORY ANALYSIS:\n- Current: 3.88Gi/4Gi (97%)\n- Growth: ~50MB/hr (LINEAR LEAK)\n- Heap: 2.1Gi in tensor_inference_cache (should be <200MB)\n- Root: InferenceTensorCache.results growing unbounded\n- Cause: rev-m7k2p1 added cache without eviction\n- FIX: Rollback to rev-j5n8q3 or add eviction policy",
        "api-gateway": "No anomalies. Memory stable.",
    },
}

TASKS = {"task_1": TASK_1, "task_2": TASK_2, "task_3": TASK_3}
