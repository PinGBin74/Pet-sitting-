ALTER TABLE pets RENAME COLUMN weight_kg TO weight;
ALTER TABLE pets RENAME COLUMN vaccinated_on TO vaccination_date;
ALTER TABLE bookings RENAME COLUMN requested_at TO created_at;
ALTER TABLE bookings ADD COLUMN pet_id VARCHAR(36) REFERENCES pets(id);
UPDATE bookings SET pet_id = json_extract(pet_snapshot, '$.pet_id');
