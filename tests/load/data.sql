-- Data for the load checks (NFR-01): approved hosts in one district and their bookings.
--
--   psql -v hosts=100 -v other_hosts=0 -v bookings=2000 -f tests/load/data.sql
--
-- hosts        approved hosts in the searched district «Центральный» (NFR-01: 100)
-- other_hosts  approved hosts in other districts: volume the search must skip
-- bookings     bookings spread over all hosts (NFR-01: 2 000)
--
-- Identifiers come from md5 of a counter: running it twice changes nothing.
-- Stays lie around today, so the search for the next weeks meets real overlaps.

\set ON_ERROR_STOP on

BEGIN;

INSERT INTO users (id, email, display_name, role)
SELECT md5('load-user' || n)::uuid, 'load-user' || n || '@example.com', 'Load user ' || n, 'user'
  FROM generate_series(1, :hosts + :other_hosts + 500) AS n
ON CONFLICT (id) DO NOTHING;

-- Hosts 1..:hosts are in the searched district, the rest elsewhere.
INSERT INTO hosts (id, user_id, district, price_per_night, capacity, status, about)
SELECT md5('load-host' || n)::uuid,
       md5('load-user' || n)::uuid,
       CASE WHEN n <= :hosts THEN 'Центральный' ELSE 'Район ' || (n % 20) END,
       500 + n % 1500,
       1 + n % 3,
       'approved',
       'Нагрузочные данные'
  FROM generate_series(1, :hosts + :other_hosts) AS n
ON CONFLICT (id) DO NOTHING;

-- 500 owners, one pet each.
INSERT INTO pets (id, owner_id, species, breed, weight, vaccination_date, notes)
SELECT md5('load-pet' || n)::uuid,
       md5('load-user' || (:hosts + :other_hosts + n))::uuid,
       CASE WHEN n % 2 = 0 THEN 'cat' ELSE 'dog' END,
       'Метис', 4 + n % 20, current_date - 100, ''
  FROM generate_series(1, 500) AS n
ON CONFLICT (id) DO NOTHING;

-- Half confirmed (they take places), the rest spread over the other statuses.
INSERT INTO bookings (id, owner_id, host_id, pet_id, pet_snapshot, check_in, check_out,
                      status, cancel_reason)
SELECT md5('load-booking' || n)::uuid,
       md5('load-user' || (:hosts + :other_hosts + 1 + n % 500))::uuid,
       md5('load-host' || (1 + n % (:hosts + :other_hosts)))::uuid,
       md5('load-pet' || (1 + n % 500))::uuid,
       jsonb_build_object('pet_id', md5('load-pet' || (1 + n % 500))::uuid, 'species', 'cat',
                          'breed', 'Метис', 'weight_kg', 4, 'vaccinated_on', current_date - 100),
       current_date - 30 + (n * 7919 % 120),
       current_date - 30 + (n * 7919 % 120) + 1 + n % 10,
       (ARRAY['confirmed', 'confirmed', 'requested', 'declined', 'cancelled'])[1 + n % 5],
       CASE WHEN n % 5 = 4 THEN 'load data' END
  FROM generate_series(1, :bookings) AS n
ON CONFLICT (id) DO NOTHING;

COMMIT;

ANALYZE users, hosts, pets, bookings;

SELECT (SELECT count(*) FROM hosts WHERE district = 'Центральный' AND status = 'approved') AS searched_hosts,
       (SELECT count(*) FROM hosts) AS all_hosts,
       (SELECT count(*) FROM bookings) AS bookings;
