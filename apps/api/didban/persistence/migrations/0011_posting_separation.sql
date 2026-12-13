-- D27: a company may require that the member who prepared any revision of a
-- journal draft does not approve and post it. Off by default for every company.
ALTER TABLE company_settings
    ADD COLUMN separate_posting_approval boolean NOT NULL DEFAULT false;
