-- 100 rows, more than the 10 rows DuckLake inlines into the catalog, so the gold
-- table built from these rows is written as Parquet files.
select
    i as example_id,
    'example ' || i as label
from range(1, 101) as t (i)
