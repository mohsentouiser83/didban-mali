CREATE TABLE messenger_pairings (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES users (id),
    channel varchar(10) NOT NULL CHECK (channel IN ('telegram', 'bale')),
    challenge_digest char(64) NOT NULL CHECK (challenge_digest ~ '^[0-9a-f]{64}$'),
    expires_at timestamptz NOT NULL,
    chat_id varchar(24),
    confirmed_at timestamptz,
    revoked_at timestamptz,
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, challenge_digest),
    CHECK ((chat_id IS NULL) = (confirmed_at IS NULL))
);

CREATE UNIQUE INDEX messenger_pairings_user_active ON messenger_pairings (company_id, channel, user_id)
    WHERE revoked_at IS NULL AND confirmed_at IS NOT NULL;
CREATE UNIQUE INDEX messenger_pairings_chat_active ON messenger_pairings (company_id, channel, chat_id)
    WHERE revoked_at IS NULL AND confirmed_at IS NOT NULL;

ALTER TABLE messenger_pairings ENABLE ROW LEVEL SECURITY;
ALTER TABLE messenger_pairings FORCE ROW LEVEL SECURITY;
CREATE POLICY company_scope ON messenger_pairings
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
