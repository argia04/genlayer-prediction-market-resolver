# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

from genlayer import *
import json


class PredictionMarketResolver(gl.Contract):
    """Resolves yes/no prediction-market questions from a designated source.

    A market is created with a question, explicit resolution criteria and a
    public source URL agreed in advance. resolve_market() fetches that
    source, an LLM determines yes / no / unresolved strictly from it, and
    validators must agree on the outcome (equivalence principle) with
    confidence within a tolerance band. A resolved market can be disputed
    exactly once with a counter-evidence URL; the dispute re-adjudicates
    using both sources and the result is final. State and aggregate stats
    live on-chain so a market contract can settle payouts from get_market().
    """

    markets: TreeMap[str, str]
    next_id: u256
    total_resolved: u256
    total_yes: u256
    total_no: u256
    total_unresolved: u256

    def __init__(self):
        self.next_id = u256(1)
        self.total_resolved = u256(0)
        self.total_yes = u256(0)
        self.total_no = u256(0)
        self.total_unresolved = u256(0)

    def _load(self, market_id: str) -> dict:
        try:
            return json.loads(self.markets[market_id])
        except KeyError:
            raise gl.vm.UserError(f"market {market_id} not found")

    def _save(self, market_id: str, record: dict):
        self.markets[market_id] = json.dumps(record)

    @staticmethod
    def _validate_url(url: str):
        if not (url.startswith("http://") or url.startswith("https://")):
            raise gl.vm.UserError("url must start with http:// or https://")
        if len(url) > 500:
            raise gl.vm.UserError("url too long (max 500 chars)")

    @staticmethod
    def _validated_outcome(leader) -> dict:
        """Return the leader result only if it has exactly the expected shape.

        Extra, missing, or wrong-typed fields are rejected so a leader result
        cannot smuggle audit-trail fields (id, question, source_url, status,
        ...) past the validators and into the stored market record.
        """
        if not isinstance(leader, dict):
            return None
        if set(leader.keys()) != {"outcome", "confidence", "key_fact", "reasoning"}:
            return None
        if leader["outcome"] not in ("yes", "no", "unresolved"):
            return None
        confidence = leader["confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, int):
            return None
        if confidence < 0 or confidence > 100:
            return None
        if not isinstance(leader["key_fact"], str) or len(leader["key_fact"]) > 1000:
            return None
        if not isinstance(leader["reasoning"], str) or len(leader["reasoning"]) > 1000:
            return None
        # Rebuild locally from the validated fields only.
        return {
            "outcome": leader["outcome"],
            "confidence": confidence,
            "key_fact": leader["key_fact"],
            "reasoning": leader["reasoning"],
        }

    def _adjudicate(self, question: str, criteria: str, source_url: str, counter_url: str) -> dict:
        def leader_fn():
            page = gl.nondet.web.render(source_url, mode="text")[:7000]
            counter = ""
            if counter_url:
                counter = gl.nondet.web.render(counter_url, mode="text")[:4000]
            prompt = f"""You are an impartial prediction-market resolution oracle.

Question: {question}
Resolution criteria: {criteria}

Designated source content (from {source_url}):
{page}

Counter-evidence content (may be empty):
{counter}

Decide strictly from the sources shown. If the designated source does not
settle the question under the criteria, answer unresolved rather than
guessing. Respond with ONLY a JSON object, no markdown:
{{"outcome": "yes" | "no" | "unresolved", "confidence": <integer 0-100>, "key_fact": "<the decisive fact from the source, or 'none'>", "reasoning": "<one or two sentences>"}}"""
            result = gl.nondet.exec_prompt(prompt, response_format="json")
            if isinstance(result, str):
                result = json.loads(result)
            outcome = str(result.get("outcome", "")).lower().strip()
            if outcome not in ("yes", "no", "unresolved"):
                outcome = "unresolved"
            confidence = max(0, min(100, int(result.get("confidence", 0))))
            return json.dumps({
                "outcome": outcome,
                "confidence": confidence,
                "key_fact": str(result.get("key_fact", ""))[:1000],
                "reasoning": str(result.get("reasoning", ""))[:1000],
            })

        def validator_fn(leader_result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            try:
                leader = self._validated_outcome(json.loads(leader_result.calldata))
            except Exception:
                return False
            if leader is None:
                return False
            mine = json.loads(leader_fn())
            if mine["outcome"] != leader["outcome"]:
                return False
            return abs(mine["confidence"] - leader["confidence"]) <= 30

        agreed = self._validated_outcome(
            json.loads(gl.vm.run_nondet_unsafe(leader_fn, validator_fn))
        )
        if agreed is None:
            raise gl.vm.UserError("leader result failed shape validation")
        return agreed

    @gl.public.write
    def create_market(self, question: str, criteria: str, source_url: str) -> str:
        if len(question.strip()) < 10 or len(question) > 500:
            raise gl.vm.UserError("question must be 10-500 chars")
        if len(criteria.strip()) < 10 or len(criteria) > 2000:
            raise gl.vm.UserError("criteria must be 10-2000 chars")
        self._validate_url(source_url)
        market_id = str(int(self.next_id))
        self.next_id = u256(int(self.next_id) + 1)
        self._save(market_id, {
            "id": market_id,
            "question": question,
            "criteria": criteria,
            "source_url": source_url,
            "counter_url": "",
            "status": "open",
            "outcome": "",
            "confidence": 0,
            "key_fact": "",
            "reasoning": "",
            "disputes_used": 0,
            "resolutions": 0,
        })
        return market_id

    @gl.public.write
    def resolve_market(self, market_id: str) -> str:
        record = self._load(market_id)
        if record["status"] not in ("open", "disputed"):
            raise gl.vm.UserError("market already resolved; dispute first if eligible")
        outcome = self._adjudicate(record["question"], record["criteria"], record["source_url"], record["counter_url"])
        # Copy only the adjudicated fields; audit fields (id, question,
        # criteria, source_url, counter_url, disputes_used) always come
        # from the stored record, never from the leader result.
        record["outcome"] = outcome["outcome"]
        record["confidence"] = outcome["confidence"]
        record["key_fact"] = outcome["key_fact"]
        record["reasoning"] = outcome["reasoning"]
        record["status"] = "final" if record["disputes_used"] > 0 else "resolved"
        record["resolutions"] = int(record["resolutions"]) + 1
        self._save(market_id, record)
        self.total_resolved = u256(int(self.total_resolved) + 1)
        if outcome["outcome"] == "yes":
            self.total_yes = u256(int(self.total_yes) + 1)
        elif outcome["outcome"] == "no":
            self.total_no = u256(int(self.total_no) + 1)
        else:
            self.total_unresolved = u256(int(self.total_unresolved) + 1)
        return json.dumps(record)

    @gl.public.write
    def dispute_market(self, market_id: str, counter_url: str) -> str:
        record = self._load(market_id)
        if record["status"] != "resolved":
            raise gl.vm.UserError("only a resolved market can be disputed")
        if int(record["disputes_used"]) >= 1:
            raise gl.vm.UserError("dispute already used")
        self._validate_url(counter_url)
        record["counter_url"] = counter_url
        record["disputes_used"] = int(record["disputes_used"]) + 1
        record["status"] = "disputed"
        self._save(market_id, record)
        return json.dumps(record)

    @gl.public.view
    def get_market(self, market_id: str) -> str:
        return json.dumps(self._load(market_id))

    @gl.public.view
    def get_stats(self) -> str:
        return json.dumps({
            "markets_created": int(self.next_id) - 1,
            "total_resolved": int(self.total_resolved),
            "total_yes": int(self.total_yes),
            "total_no": int(self.total_no),
            "total_unresolved": int(self.total_unresolved),
        })
