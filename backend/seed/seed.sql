INSERT INTO categories (name)
VALUES ('SUV'), ('Sedan'), ('Hatchback')
ON CONFLICT DO NOTHING;

INSERT INTO cars (registration, model, category_id, daily_rate, status)
SELECT
  v.registration,
  v.model,
  c.id AS category_id,
  v.daily_rate::numeric,
  v.status
FROM (
  VALUES
    ('UP14AB1001', 'Hyundai Creta', 'SUV', 2800.00, 'available'),
    ('UP14AB1002', 'Maruti Dzire', 'Sedan', 1800.00, 'available'),
    ('UP14AB1003', 'Tata Altroz', 'Hatchback', 1600.00, 'available')
) AS v(registration, model, category_name, daily_rate, status)
JOIN categories c ON c.name = v.category_name
ON CONFLICT (registration) DO NOTHING;
