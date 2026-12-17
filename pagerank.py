"""Step 4: PageRank over the crawled link graph.

PR(p) = (1 - d) / N + d * sum(PR(q) / outlinks(q) for every q linking to p)

Pages with no outgoing links ("dangling" pages) would leak rank out of the
graph, so their rank is spread evenly over all pages each iteration.
"""


def build_graph(pages):
    """Map each crawled page id to the ids of crawled pages it links to.

    Links to pages we never downloaded are ignored: they are not in the index.
    Links to an alias (e.g. a redirect URL) count for the page it points to.
    """
    url_to_id = {}
    for page in pages:
        for url in [page["url"], *page.get("aliases", [])]:
            url_to_id[url] = page["id"]
    graph = {}
    for page in pages:
        targets = {url_to_id[link] for link in page["links"] if link in url_to_id}
        targets.discard(page["id"])  # ignore self-links
        graph[page["id"]] = sorted(targets)
    return graph


def pagerank(graph, damping=0.85, iterations=50):
    """Return {page_id: rank}. Ranks sum to 1. O(iterations * (N + E))."""
    n = len(graph)
    if n == 0:
        return {}

    rank = {node: 1.0 / n for node in graph}
    for _ in range(iterations):
        dangling_sum = sum(rank[node] for node, out in graph.items() if not out)
        base = (1 - damping) / n + damping * dangling_sum / n
        new_rank = {node: base for node in graph}
        for node, out in graph.items():
            if out:
                share = damping * rank[node] / len(out)
                for target in out:
                    new_rank[target] += share
        rank = new_rank
    return rank


def normalize(rank):
    """Scale ranks to 0..1 (best page = 1) so they mix well with BM25."""
    if not rank:
        return {}
    top = max(rank.values())
    return {node: value / top for node, value in rank.items()}
