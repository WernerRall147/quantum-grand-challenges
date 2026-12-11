"""The knowledge base has to be repointable, or nobody but its author can run it.

SEARCH_ENDPOINT and OPENAI_ENDPOINT were module-level literals naming one tenant's
resources. The README told readers to run the CLI evaluator with nothing but `az login`,
which was never true for anyone outside that tenant: there was no override short of
editing the source. The Container App had been setting SEARCH_ENDPOINT and
AZURE_OPENAI_ENDPOINT the whole time and no code read either.
"""

import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

MODULE = "knowledge.search.kb_client"


def _reload(monkeypatch, **env):
    for key, value in env.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    return importlib.reload(importlib.import_module(MODULE))


@pytest.fixture(autouse=True)
def _restore_module_defaults():
    """Leave the module as it was found, or later tests inherit a fake endpoint."""
    yield
    for key in ("SEARCH_ENDPOINT", "AZURE_OPENAI_ENDPOINT", "QGC_EMBEDDING_DEPLOYMENT",
                "QGC_ALGORITHM_INDEX"):
        __import__("os").environ.pop(key, None)
    importlib.reload(importlib.import_module(MODULE))


class TestEndpointsAreOverridable:
    def test_search_endpoint_follows_the_environment(self, monkeypatch):
        kb = _reload(monkeypatch, SEARCH_ENDPOINT="https://someone-else.search.windows.net")

        assert kb.SEARCH_ENDPOINT == "https://someone-else.search.windows.net"

    def test_openai_endpoint_follows_the_environment(self, monkeypatch):
        kb = _reload(monkeypatch, AZURE_OPENAI_ENDPOINT="https://someone-else.openai.azure.com/")

        assert kb.OPENAI_ENDPOINT == "https://someone-else.openai.azure.com/"

    def test_embedding_deployment_follows_the_environment(self, monkeypatch):
        kb = _reload(monkeypatch, QGC_EMBEDDING_DEPLOYMENT="my-embeddings")

        assert kb.EMBEDDING_DEPLOYMENT == "my-embeddings"

    def test_algorithm_index_follows_the_environment(self, monkeypatch):
        """So a retrieval check can query a staging copy without touching production."""
        kb = _reload(monkeypatch, QGC_ALGORITHM_INDEX="quantum-algorithms-staging")

        assert kb.ALGORITHM_INDEX == "quantum-algorithms-staging"

    def test_defaults_are_unchanged_when_nothing_is_set(self, monkeypatch):
        kb = _reload(
            monkeypatch,
            SEARCH_ENDPOINT=None,
            AZURE_OPENAI_ENDPOINT=None,
            QGC_EMBEDDING_DEPLOYMENT=None,
            QGC_ALGORITHM_INDEX=None,
        )

        assert kb.SEARCH_ENDPOINT == "https://qgcsearcheval.search.windows.net"
        assert kb.OPENAI_ENDPOINT == "https://qgc-openai.openai.azure.com/"
        assert kb.EMBEDDING_DEPLOYMENT == "text-embedding-3-large"
        assert kb.ALGORITHM_INDEX == "quantum-algorithms"

    def test_no_endpoint_literal_is_left_hardcoded(self, monkeypatch):
        """Both search clients read the module constant, so an override must reach both.

        Asserting on the source rather than on a client instance, because building one
        needs Azure credentials this test deliberately does not have.
        """
        source = (ROOT / "knowledge" / "search" / "kb_client.py").read_text(encoding="utf-8")
        literal_assignments = [
            line for line in source.splitlines()
            if line.startswith(("SEARCH_ENDPOINT =", "OPENAI_ENDPOINT ="))
            and "os.environ.get" not in line
        ]

        assert not literal_assignments, (
            f"endpoint pinned to one tenant: {literal_assignments}"
        )


class TestTheAlgorithmQuery:
    """How the hybrid query is built (#332), checked against a client that records it.

    Keyword search over whole notes let the longest rank first for unrelated questions, and
    at equal weights first place on keywords counted as much as first place on meaning.
    """

    @pytest.fixture
    def query(self, monkeypatch):
        kb_module = importlib.import_module(MODULE)
        kb = kb_module.QuantumKnowledgeBase.__new__(kb_module.QuantumKnowledgeBase)
        sent = {}

        class Recorder:
            def search(self, **kwargs):
                sent.update(kwargs)
                return [{"name": "Shor's Algorithm", "category": "Number Theory",
                         "speedup_class": "superpolynomial",
                         "troyer_verdict": "QUANTUM_ADVANTAGE", "io_bottleneck": False,
                         "naturally_quantum": False, "content": "Shor's Algorithm: the note",
                         "@search.score": 0.05}]

        kb.search_client = Recorder()
        kb._papers_search_client = None
        kb.last_search_mode = "uninitialised"
        monkeypatch.setattr(kb, "_embed", lambda text: [0.1, 0.2])
        matches = kb.search_algorithms("factor a 2048-bit RSA integer", top=3)
        return kb, sent, matches

    def test_keywords_are_matched_against_the_summary_only(self, query):
        kb, sent, _ = query

        assert sent["search_fields"] == ["summary"]
        assert kb.last_search_mode == "hybrid"

    def test_every_nearest_entry_outranks_a_keyword_only_match(self, query):
        """Reciprocal rank fusion gives rank r (from 0) weight / (60 + r)."""
        _, sent, _ = query
        (vector,) = sent["vector_queries"]
        farthest = vector.k_nearest_neighbors - 1

        assert vector.fields == "embedding"
        assert vector.weight / (60 + farthest) > 1 / 60

    def test_the_summary_is_matched_but_never_returned(self, query):
        _, sent, matches = query

        assert "summary" not in sent["select"]
        assert matches[0]["content"] == "Shor's Algorithm: the note"


class TestCommittedKnowledgeFallback:
    def test_algorithm_search_uses_the_committed_index_without_azure_search(self):
        kb_module = importlib.import_module(MODULE)
        kb = kb_module.QuantumKnowledgeBase.__new__(kb_module.QuantumKnowledgeBase)
        kb.search_client = None
        kb._papers_search_client = None
        kb.last_search_mode = "uninitialised"

        matches = kb.search_algorithms("factor a 2048-bit RSA integer", top=3)

        assert matches
        assert matches[0]["name"] == "Shor's Algorithm"
        assert kb.last_search_mode == "local-fallback"

    def test_local_fallback_preserves_labelled_router_cases(self):
        from agents.classifier.platform_router import route_platform

        kb_module = importlib.import_module(MODULE)
        kb = kb_module.QuantumKnowledgeBase.__new__(kb_module.QuantumKnowledgeBase)
        kb.search_client = None
        kb._papers_search_client = None
        kb.last_search_mode = "uninitialised"
        cases = json.loads(
            (ROOT / "agents" / "evaluations" / "cases.json").read_text(encoding="utf-8")
        )["cases"]

        failed = []
        for case in cases:
            expected = case.get("expect_platform")
            if not expected:
                continue
            matches = kb.search_algorithms(case["problem"], top=3)
            routing = route_platform(
                case["problem"],
                matches,
                matches[0]["score"] if matches else 0,
            )
            if routing["platform"] not in expected.split("|"):
                failed.append(
                    (case["id"], routing["platform"], matches[0]["name"] if matches else None)
                )

        assert failed == []


class TestSeederIsSelfHostable:
    """Populating the index is the other half of running this yourself.

    The seeder is the only documented way to fill the index, and it hardcoded three
    endpoints and connected to Cosmos unconditionally - a store the evaluator stopped
    reading in #156. So the reader being repointable was not enough to self-host.
    """

    SOURCE = ROOT / "knowledge" / "seed_knowledge_base.py"

    def test_seeder_endpoints_are_not_hardcoded(self):
        literals = [
            line for line in self.SOURCE.read_text(encoding="utf-8").splitlines()
            if line.startswith(("COSMOS_ENDPOINT =", "SEARCH_ENDPOINT =", "OPENAI_ENDPOINT ="))
            and "os.environ.get" not in line
        ]

        assert not literals, f"seeder endpoint pinned to one tenant: {literals}"

    def test_seeder_imports_without_the_cosmos_package(self):
        """azure-cosmos is only pinned because this module imported it at import time."""
        source = self.SOURCE.read_text(encoding="utf-8")
        module_level = [
            line for line in source.splitlines()
            if line.startswith("from azure.cosmos") or line.startswith("import azure.cosmos")
        ]

        assert not module_level, (
            f"Cosmos imported at module level, so the seeder cannot run without it: {module_level}"
        )

    def test_cosmos_seeding_is_off_unless_asked_for(self, monkeypatch):
        monkeypatch.delenv("QGC_SEED_COSMOS", raising=False)
        seeder = importlib.reload(importlib.import_module("knowledge.seed_knowledge_base"))

        assert seeder.SEED_COSMOS is False

        monkeypatch.setenv("QGC_SEED_COSMOS", "1")
        seeder = importlib.reload(importlib.import_module("knowledge.seed_knowledge_base"))

        assert seeder.SEED_COSMOS is True


class TestSeederCannotReachTheLiveIndexByAccident:
    """A staging run must not be one typo or one missing argument away from production.

    Testing a retrieval change (#332) means seeding a copy of the index, and the seeder
    used to write quantum-algorithms and quantum-papers whatever it was asked. Every write
    path now refuses the production indexes unless --live was given, and these tests stand
    in for Azure with clients that fail if they are ever built.
    """

    @pytest.fixture
    def seeder(self, monkeypatch):
        seeder = importlib.import_module("knowledge.seed_knowledge_base")

        def built(*args, **kwargs):
            raise AssertionError("a client was built before the guard stopped the run")

        for name in ("SearchIndexClient", "SearchClient", "get_credential",
                     "get_search_credential", "get_openai_client"):
            monkeypatch.setattr(seeder, name, built)
        return seeder

    @pytest.mark.parametrize("index", ["quantum-algorithms", "quantum-papers"])
    def test_the_production_indexes_are_refused_without_live(self, seeder, index):
        with pytest.raises(SystemExit, match="Refusing"):
            seeder.refuse_unless_live(index, live=False)

    def test_a_copy_is_allowed(self, seeder):
        seeder.refuse_unless_live("quantum-algorithms-staging-332", live=False)

    def test_naming_the_live_index_as_a_copy_stops_before_any_client(self, seeder):
        with pytest.raises(SystemExit, match="Refusing"):
            seeder.main(["--index", "quantum-algorithms"])

    def test_no_target_is_an_error_not_a_default(self, seeder):
        with pytest.raises(SystemExit) as stopped:
            seeder.main([])
        assert stopped.value.code == 2

    @pytest.mark.parametrize("write", [
        lambda s: s.create_search_index(object(), "quantum-algorithms"),
        lambda s: s.create_papers_search_index(object()),
        lambda s: s.index_algorithms_in_search(object(), object(), "quantum-algorithms"),
    ], ids=["create-index", "create-papers-index", "upload"])
    def test_every_write_path_refuses_on_its_own(self, seeder, write):
        """A script that imports these functions gets the same refusal as the CLI."""
        with pytest.raises(SystemExit, match="Refusing"):
            write(seeder)

    def test_a_copy_touches_only_its_own_index(self, seeder, monkeypatch):
        written = []
        monkeypatch.setattr(seeder, "get_credential", lambda: None)
        monkeypatch.setattr(seeder, "get_search_credential", lambda: None)
        monkeypatch.setattr(seeder, "get_openai_client", lambda credential: None)
        monkeypatch.setattr(seeder, "SEED_COSMOS", True)
        monkeypatch.setattr(seeder, "get_cosmos_client", lambda: written.append("cosmos"))
        monkeypatch.setattr(seeder, "create_search_index",
                            lambda cred, name, live=False: written.append(("index", name, live)))
        monkeypatch.setattr(seeder, "create_papers_search_index",
                            lambda cred, live=False: written.append("papers"))
        monkeypatch.setattr(seeder, "index_algorithms_in_search",
                            lambda cred, oai, name, live=False: written.append(("upload", name, live)))

        seeder.main(["--index", "quantum-algorithms-staging-332"])

        assert written == [("index", "quantum-algorithms-staging-332", False),
                           ("upload", "quantum-algorithms-staging-332", False)]


class TestReseedingIsAdditive:
    """A live reseed may add the summary field, and must change nothing already deployed.

    Azure AI Search rejects a change to most attributes of an existing field, and would apply
    one to retrievable silently: a vector field left without hidden=True turns retrievable.
    The deployed algorithm index had these nine fields before #332 and both deployed vector
    fields are hidden; the definitions the seeder sends are checked against that here with
    an index client that records instead of sending.
    """

    DEPLOYED_BEFORE_332 = ["id", "name", "category", "speedup_class", "content",
                           "troyer_verdict", "io_bottleneck", "naturally_quantum", "embedding"]

    @pytest.fixture
    def sent(self, monkeypatch):
        seeder = importlib.import_module("knowledge.seed_knowledge_base")
        indexes = {}

        class Recorder:
            def __init__(self, *args, **kwargs):
                pass

            def create_or_update_index(self, index):
                indexes[index.name] = index
                return index

        monkeypatch.setattr(seeder, "SearchIndexClient", Recorder)
        seeder.create_search_index(None, "quantum-algorithms", live=True)
        seeder.create_papers_search_index(None, live=True)
        return indexes

    def test_the_algorithm_index_only_gains_the_summary(self, sent):
        names = [field.name for field in sent["quantum-algorithms"].fields]

        assert names == self.DEPLOYED_BEFORE_332 + ["summary"]

    @pytest.mark.parametrize("index", ["quantum-algorithms", "quantum-papers"])
    def test_vector_fields_stay_hidden(self, sent, index):
        vector = next(f for f in sent[index].fields if f.name == "embedding")

        assert vector.hidden is True
