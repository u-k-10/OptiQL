#!/usr/bin/env python3
import subprocess
import json
import sys
from datetime import datetime

BASE_URL = "http://127.0.0.1:8000/api/v1"

# Test queries
test_queries = {
    "simple_where": "SELECT * FROM customers WHERE country = 'USA'",
    "join": "SELECT c.customer_id, c.name, COUNT(*) FROM customers c LEFT JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.name",
    "date_function": "SELECT * FROM orders WHERE EXTRACT(YEAR FROM order_date) = 2025",
    "order_limit": "SELECT customer_id, total_amount FROM orders ORDER BY total_amount DESC LIMIT 10",
    "group_having": "SELECT customer_id, COUNT(*) FROM orders GROUP BY customer_id HAVING COUNT(*) > 3"
}

print("\n" + "=" * 80)
print("POSTGRESQL EVIDENCE-BASED OPTIMIZATION VERIFICATION")
print("=" * 80)
print(f"Backend: {BASE_URL}")
print(f"Started: {datetime.now().isoformat()}")
print("=" * 80)

pass_count = 0
fail_count = 0

for test_name, query in test_queries.items():
    print(f"\nTEST: {test_name}")
    print(f"Query: {query[:70]}...")
    
    cmd = ['curl', '-s', '-X', 'POST', f'{BASE_URL}/optimize',
           '-H', 'Content-Type: application/json',
           '-d', json.dumps({"query": query, "dialect": "postgres"})]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        response = json.loads(result.stdout)
        
        status = response.get("status", "unknown")
        print(f"Response status: {status}")
        
        # Check for HEURISTIC_FALLBACK
        warnings = response.get("warnings", [])
        has_heuristic = any("HEURISTIC" in str(w).upper() for w in warnings)
        
        if has_heuristic:
            print("⚠️  HEURISTIC_FALLBACK detected - not using DATABASE_EVIDENCE")
            fail_count += 1
        elif status in ["optimized", "analyzed", "rewritten"]:
            print("✅ PASS")
            pass_count += 1
            
            # Show some response fields
            if "analysis" in response and "score" in response["analysis"]:
                print(f"   Analysis score: {response['analysis']['score']}")
        else:
            print(f"❌ FAIL - unexpected status: {status}")
            fail_count += 1
            
    except Exception as e:
        print(f"❌ FAIL: {str(e)[:80]}")
        fail_count += 1

print("\n" + "=" * 80)
print(f"SUMMARY: {pass_count} PASSED, {fail_count} FAILED out of {len(test_queries)}")
print("=" * 80)
