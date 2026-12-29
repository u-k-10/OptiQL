#!/bin/bash

echo "================================================================"
echo "NEON / PostgreSQL Evidence-Based Optimization Verification"
echo "================================================================"
echo ""

BASE_URL="http://127.0.0.1:8000/api/v1"

# Test queries
declare -A QUERIES=(
    ["simple_where"]="SELECT * FROM customers WHERE country = 'USA'"
    ["join"]="SELECT c.name, COUNT(*) as order_count FROM customers c LEFT JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.name"
    ["date_function"]="SELECT * FROM orders WHERE EXTRACT(YEAR FROM order_date) = 2025"
    ["order_limit"]="SELECT * FROM orders ORDER BY total_amount DESC LIMIT 10"
    ["group_having"]="SELECT customer_id, COUNT(*) as cnt FROM orders GROUP BY customer_id HAVING COUNT(*) > 3"
    ["cte"]="WITH top_customers AS (SELECT customer_id FROM orders GROUP BY customer_id ORDER BY COUNT(*) DESC LIMIT 5) SELECT c.name, COUNT(*) FROM customers c JOIN top_customers tc ON c.customer_id = tc.customer_id JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.name"
)

test_count=0
pass_count=0

for test_name in "${!QUERIES[@]}"; do
    test_count=$((test_count + 1))
    query="${QUERIES[$test_name]}"
    
    echo ""
    echo "TEST $test_count: $test_name"
    echo "Query: $query"
    echo "---"
    
    response=$(curl -s -X POST "$BASE_URL/optimize" \
        -H "Content-Type: application/json" \
        -d "{\"query\": \"$query\", \"dialect\": \"postgres\"}")
    
    echo "Response received:"
    echo "$response" | jq . 2>/dev/null || echo "$response"
    
    # Check for key fields
    has_execution_plan=$(echo "$response" | jq 'has("execution_plan")' 2>/dev/null)
    has_analysis=$(echo "$response" | jq '.analysis | has("structure")' 2>/dev/null)
    
    if [ "$has_execution_plan" == "true" ] || [ "$has_analysis" == "true" ]; then
        echo "✅ PASS: Response structure valid"
        pass_count=$((pass_count + 1))
    else
        echo "❌ FAIL: Missing execution_plan or analysis"
    fi
    
    echo ""
done

echo ""
echo "================================================================"
echo "SUMMARY: $pass_count/$test_count tests passed"
echo "================================================================"
