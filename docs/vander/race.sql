-- Disposable feasibility fixture. Requires a new empty database with one test tenant.
CREATE TABLE limits_fixture(
  id int PRIMARY KEY, cap bigint NOT NULL, held bigint NOT NULL DEFAULT 0,
  spent bigint NOT NULL DEFAULT 0, CHECK (held>=0 AND spent>=0 AND held+spent<=cap)
);
INSERT INTO limits_fixture(id,cap) SELECT x, CASE WHEN x=4 THEN 100 ELSE 200 END FROM generate_series(1,6) x;
CREATE TABLE holds_fixture(k int PRIMARY KEY, amount bigint NOT NULL CHECK(amount>0), final bigint);
CREATE TABLE journal_fixture(k int PRIMARY KEY REFERENCES holds_fixture, debit bigint NOT NULL CHECK(debit>=0));

CREATE FUNCTION reserve_fixture(req int, amount_u bigint) RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE previous bigint;
BEGIN
  PERFORM id FROM limits_fixture ORDER BY id FOR UPDATE;
  SELECT amount INTO previous FROM holds_fixture WHERE k=req;
  IF FOUND THEN
    IF previous<>amount_u THEN RAISE EXCEPTION 'conflict'; END IF;
    RETURN true;
  END IF;
  IF EXISTS(SELECT FROM limits_fixture WHERE held+spent+amount_u>cap) THEN RETURN false; END IF;
  INSERT INTO holds_fixture VALUES(req,amount_u,NULL);
  UPDATE limits_fixture SET held=held+amount_u;
  RETURN true;
END $$;

CREATE FUNCTION settle_fixture(req int, measured bigint) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE x holds_fixture%ROWTYPE;
DECLARE d bigint;
BEGIN
  PERFORM id FROM limits_fixture ORDER BY id FOR UPDATE;
  SELECT * INTO STRICT x FROM holds_fixture WHERE k=req FOR UPDATE;
  IF x.final IS NOT NULL THEN RETURN x.final; END IF;
  d := least(measured,x.amount);
  INSERT INTO journal_fixture VALUES(req,d);
  UPDATE holds_fixture SET final=d WHERE k=req;
  UPDATE limits_fixture SET held=held-x.amount,spent=spent+d;
  RETURN d;
END $$;
