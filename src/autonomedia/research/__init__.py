"""Hot topics (plan Phase 7): research that runs only when the operator clicks.

One run fetches the enabled public feeds (``sources``), keeps titles, snippets
and links (never article bodies), drops duplicates, and groups the items into
topics (``cluster``). Every topic cites the items it came from; a topic whose
citations do not exist is dropped. Brands and ideas are matched to topics in
code, never by the model. Runs are archived (``store``) and browsable on the
Topics page; "Use topic" starts an ordinary one-shot idea that remembers the
topic it came from (``ideas.source_topic_id``). Nothing here posts.
"""
