CREATE TABLE IF NOT EXISTS public.g2p_register_refugees (
    internal_record_id TEXT PRIMARY KEY,
    functional_record_id TEXT,
    foundational_id TEXT,
    record_name TEXT,
    first_name TEXT,
    middle_name TEXT,
    last_name TEXT,
    gender TEXT,
    birth_date DATE,
    nationality TEXT,
    country_of_origin TEXT,
    legal_status TEXT,
    presence_status TEXT,
    record_status TEXT,
    arrival_date DATE,
    address_line_1 TEXT,
    country_code TEXT,
    lifecycle_status TEXT,
    marital_status TEXT,
    language_code TEXT,
    income_level TEXT,
    security_screening_status TEXT,
    unaccompanied_separated_status TEXT,
    duplicate_check_result TEXT,
    auth_result TEXT
);

INSERT INTO public.g2p_register_refugees (
    internal_record_id, functional_record_id, foundational_id, record_name,
    first_name, last_name, gender, birth_date, nationality, country_of_origin,
    legal_status, presence_status, record_status, arrival_date, address_line_1,
    country_code, lifecycle_status, marital_status, language_code
) VALUES
    ('ci-refugee-001', 'RF-CI-001', 'FID-CI-001', 'Amina One', 'Amina', 'One', 'FEMALE', '1990-01-01', 'SSD', 'SSD', 'RECOGNISED_REFUGEE', 'PRESENT', 'ACTIVE', '2020-01-01', 'Camp A', 'UGA', 'ACTIVE', 'SINGLE', 'ENGLISH'),
    ('ci-refugee-002', 'RF-CI-002', 'FID-CI-002', 'Amina Two', 'Amina', 'Two', 'FEMALE', '1992-02-02', 'SSD', 'SSD', 'RECOGNISED_REFUGEE', 'PRESENT', 'ACTIVE', '2020-02-01', 'Camp A', 'UGA', 'ACTIVE', 'MARRIED', 'ARABIC'),
    ('ci-refugee-003', 'RF-CI-003', 'FID-CI-003', 'John Three', 'John', 'Three', 'MALE', '1988-03-03', 'COD', 'COD', 'RECOGNISED_REFUGEE', 'PRESENT', 'ACTIVE', '2019-03-01', 'Camp B', 'UGA', 'ACTIVE', 'SINGLE', 'FRENCH'),
    ('ci-refugee-004', 'RF-CI-004', 'FID-CI-004', 'Amina Four', 'Amina', 'Four', 'FEMALE', '1995-04-04', 'SOM', 'SOM', 'ASYLUM_SEEKER_LODGED', 'PRESENT', 'ACTIVE', '2021-04-01', 'Camp B', 'UGA', 'ACTIVE', 'SINGLE', 'SOMALI'),
    ('ci-refugee-005', 'RF-CI-005', 'FID-CI-005', 'Amina Five', 'Amina', 'Five', 'FEMALE', '1970-05-05', 'SSD', 'SSD', 'RECOGNISED_REFUGEE', 'DECEASED', 'CLOSED', '2010-05-01', 'Camp C', 'UGA', 'DECEASED', 'SINGLE', 'ENGLISH')
ON CONFLICT (internal_record_id) DO NOTHING;
