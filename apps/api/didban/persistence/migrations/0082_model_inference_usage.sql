ALTER TABLE provider_request_events
    ADD COLUMN inference_attempt_at timestamptz,
    ADD CONSTRAINT provider_inference_usage_is_attempt
        CHECK (inference_attempt_at IS NULL OR state = 'in_flight');

CREATE INDEX provider_inference_usage_by_day
    ON provider_request_events (company_id, inference_attempt_at)
    WHERE inference_attempt_at IS NOT NULL;
