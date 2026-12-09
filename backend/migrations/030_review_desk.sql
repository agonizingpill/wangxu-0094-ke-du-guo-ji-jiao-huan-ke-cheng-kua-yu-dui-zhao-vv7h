-- Weekly review desk: campus review deadlines and fair-rotation counters.
CREATE TABLE campus_deadline (
    campus text PRIMARY KEY,
    review_deadline date NOT NULL
);

CREATE TABLE review_rotation (
    course_code text PRIMARY KEY REFERENCES partner_course(code),
    positioned integer NOT NULL DEFAULT 0 CHECK (positioned >= 0),
    missed integer NOT NULL DEFAULT 0 CHECK (missed >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);
