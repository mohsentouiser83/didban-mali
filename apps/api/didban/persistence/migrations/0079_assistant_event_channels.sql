ALTER TABLE assistant_request_events
    ADD COLUMN channel varchar(12),
    ADD CONSTRAINT assistant_request_events_channel_check
        CHECK (channel IN ('application', 'telegram', 'bale'));
