-- 100 rows, more than the 10 rows DuckLake inlines into the catalog, so the gold
-- table built from these rows is written as Parquet files.
select
    t.i as example_id,
    -- label is a keyword, but the tests and the unit test use this column name.
    'example ' || t.i as label  -- noqa: RF04
from range(1, 101) as t (i)
