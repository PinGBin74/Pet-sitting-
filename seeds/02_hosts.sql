INSERT INTO hosts (id, user_id, district, price_per_night, capacity, status) VALUES
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1',
     'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1',
     'District', 1000, 5, 'approved')
ON CONFLICT (id) DO NOTHING;