INSERT INTO hosts (id, user_id, district, price_per_night, capacity, status) VALUES
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1',
     'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2',
     'Центральный', 1000, 2, 'approved')
ON CONFLICT (id) DO NOTHING;
