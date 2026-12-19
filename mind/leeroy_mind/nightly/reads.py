"""Read-only night planning with a worker-owned Store and persona cache."""
from dataclasses import replace
from collections import Counter

from leeroy_mind.personas.io import PersonaCache
from leeroy_mind.storage.reads import read


async def read_context(ctx, question):
    # NightContext's replace creates a new memo; no live cache or writer crosses
    # to the worker. Its snapshot cannot accidentally commit a unit.
    template = replace(ctx, store=None, personas=None, writer=None,
                       reasoner=None, embedder=None, arbiter=None,
                       asker=None, extract_thread=None, failures=Counter(), plan=dict(ctx.plan))
    def owned(store):
        personas = PersonaCache(store)
        if template.tuning is not None:
            personas.set_tuning(template.tuning)
        scoped = replace(template, store=store, personas=personas)
        return question(scoped)
    return await read(ctx.store, owned)
