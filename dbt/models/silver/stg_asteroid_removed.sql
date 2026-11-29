-- Asteroids Sentry took off its risk list: the game and the star schema leave them out.
select
    doc ->> 'des' as des,
    (doc ->> 'removed')::timestamp as removed_at
from ({{ current_batch('sentry_removed') }}) as batch
