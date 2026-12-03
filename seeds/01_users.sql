INSERT INTO users (id, email, display_name, role) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1', 'owner@example.com',       'Owner',       'visitor'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2', 'participant@example.com', 'Participant', 'visitor')
ON CONFLICT (id) DO NOTHING;