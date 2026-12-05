-- SPOILER: exercise 2. Try it yourself first!

-- Total dollars by funding stream, across all projects:
SELECT stream, SUM(amount) AS total
FROM funding
GROUP BY stream
ORDER BY total DESC;

-- Harder: total by kind, only for projects that are not planned.
-- Needs a JOIN because status lives in projects, not funding.
SELECT f.kind, SUM(f.amount) AS total
FROM funding f
JOIN projects p ON p.id = f.project_id
WHERE p.status != 'planned'
GROUP BY f.kind
ORDER BY total DESC;

-- Exercise 4 answer: test_funding_never_exceeds_cost fails,
-- because $3,763M + $500M > the $3,900M stated cost.
