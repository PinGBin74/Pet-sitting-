INSERT INTO pets (id, owner_id, species, breed, weight) VALUES
    ('cccccccc-cccc-cccc-cccc-ccccccccccc1',
     'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1',
     'dog', 'Корги', 11.5)
ON CONFLICT (id) DO NOTHING;
