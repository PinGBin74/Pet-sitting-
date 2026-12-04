INSERT INTO users (id, email, display_name, role) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1', 'owner@example.com', 'Owner', 'user'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2', 'host@example.com',  'Host',  'user'),
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa3', 'moderator@example.com', 'Moderator', 'moderator')
ON CONFLICT (id) DO NOTHING;
