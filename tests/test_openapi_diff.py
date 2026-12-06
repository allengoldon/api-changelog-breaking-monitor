"""Unit tests for semantic OpenAPI 3.x & Swagger 2.0 breaking-change diff engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ACTOR_ROOT = Path(__file__).resolve().parents[1]
if str(ACTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACTOR_ROOT))

from src.openapi_diff import diff_openapi_documents, fingerprint_spec, is_openapi_document, resolve_ref  # noqa: E402


class TestOpenAPIDiff(unittest.TestCase):
    def _base_spec_v1(self) -> dict:
        return {
            "openapi": "3.0.3",
            "info": {"title": "Payments API", "version": "1.0.0"},
            "components": {
                "securitySchemes": {
                    "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
                    "LegacyToken": {"type": "http", "scheme": "bearer"},
                },
                "schemas": {
                    "ChargeRequest": {
                        "type": "object",
                        "required": ["amount"],
                        "properties": {
                            "amount": {"type": "integer"},
                            "currency": {"type": "string", "enum": ["USD", "EUR", "JPY"]},
                            "note": {"type": "string"},
                        },
                    },
                    "ChargeResponse": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "legacy_fee": {"type": "integer"},
                            "status": {"type": "string"},
                        },
                    },
                },
            },
            "paths": {
                "/v1/charges": {
                    "get": {
                        "parameters": [
                            {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer"}},
                            {
                                "name": "status",
                                "in": "query",
                                "required": False,
                                "schema": {"type": "string", "enum": ["paid", "pending", "failed"]},
                            },
                        ],
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {"$ref": "#/components/schemas/ChargeResponse"}
                                    }
                                },
                            }
                        },
                    },
                    "post": {
                        "requestBody": {
                            "required": False,
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ChargeRequest"}
                                }
                            },
                        },
                        "responses": {"201": {"description": "created"}},
                    },
                },
                "/v1/legacy": {
                    "delete": {
                        "responses": {"204": {"description": "deleted"}},
                    }
                },
            },
        }

    def test_detects_comprehensive_breaking_deprecations_and_additions(self) -> None:
        v1 = self._base_spec_v1()
        v2 = {
            "openapi": "3.0.3",
            "info": {"title": "Payments API", "version": "2.0.0"},
            "components": {
                "securitySchemes": {
                    "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
                },
                "schemas": {
                    "ChargeRequest": {
                        "type": "object",
                        "required": ["amount", "note", "idempotency_key"],
                        "properties": {
                            "amount": {"type": "string"},  # type changed
                            "currency": {"type": "string", "enum": ["USD", "EUR"]},  # JPY removed
                            "note": {"type": "string"},  # became required
                            "idempotency_key": {"type": "string"},  # new required body field
                        },
                    },
                    "ChargeResponse": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "status": {"type": "integer", "deprecated": True},  # type changed + deprecated
                            # legacy_fee removed!
                        },
                    },
                },
            },
            "paths": {
                "/v1/charges": {
                    "get": {
                        "deprecated": True,
                        "security": [{"ApiKeyAuth": []}],  # auth added
                        "parameters": [
                            {"name": "limit", "in": "query", "required": True, "schema": {"type": "string"}},
                            {
                                "name": "status",
                                "in": "query",
                                "required": False,
                                "schema": {"type": "string", "enum": ["paid", "pending"]},  # failed removed
                            },
                            {"name": "region", "in": "query", "required": True, "schema": {"type": "string"}},
                        ],
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {"$ref": "#/components/schemas/ChargeResponse"}
                                    }
                                },
                            }
                        },
                    },
                    "post": {
                        "requestBody": {
                            "required": True,  # became required
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ChargeRequest"}
                                }
                            },
                        },
                        "responses": {"201": {"description": "created"}},
                    },
                },
                "/v2/refunds": {
                    "post": {"responses": {"201": {"description": "refunded"}}},
                },
            },
        }

        findings = diff_openapi_documents(
            v1,
            v2,
            target_name="Payments",
            source_url="https://api.example.com/openapi.json",
            detected_at="2026-12-06T07:00:00Z",
        )
        codes = {f.change_code for f in findings}
        expected_codes = {
            "API_VERSION_CHANGED",
            "AUTH_SCHEME_REMOVED",
            "ENDPOINT_PATH_REMOVED",
            "ENDPOINT_PATH_ADDED",
            "ENDPOINT_DEPRECATED",
            "ENDPOINT_AUTH_ADDED",
            "REQUIRED_PARAM_ADDED",
            "PARAM_BECAME_REQUIRED",
            "PARAM_TYPE_CHANGED",
            "PARAM_ENUM_REMOVED",
            "REQUEST_BODY_BECAME_REQUIRED",
            "REQUIRED_BODY_FIELD_ADDED",
            "BODY_FIELD_BECAME_REQUIRED",
            "BODY_FIELD_TYPE_CHANGED",
            "BODY_ENUM_REMOVED",
            "RESPONSE_FIELD_REMOVED",
            "RESPONSE_FIELD_TYPE_CHANGED",
            "RESPONSE_FIELD_DEPRECATED",
        }
        for code in expected_codes:
            self.assertIn(code, codes, msg=f"Missing expected change code {code}. Got: {sorted(codes)}")

        breaking = [f for f in findings if f.severity == "BREAKING"]
        self.assertGreaterEqual(len(breaking), 14)

    def test_swagger_2_0_compatibility_and_cycle_safe_ref(self) -> None:
        s1 = {
            "swagger": "2.0",
            "info": {"title": "Legacy", "version": "1.0"},
            "definitions": {
                "Node": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "child": {"$ref": "#/definitions/Node"},  # recursive ref!
                    },
                }
            },
            "paths": {
                "/nodes": {
                    "get": {
                        "responses": {
                            "200": {"description": "ok", "schema": {"$ref": "#/definitions/Node"}}
                        }
                    }
                }
            },
        }
        s2 = {
            "swagger": "2.0",
            "info": {"title": "Legacy", "version": "1.1"},
            "definitions": {
                "Node": {
                    "type": "object",
                    "properties": {
                        "child": {"$ref": "#/definitions/Node"},
                    },
                }
            },
            "paths": {
                "/nodes": {
                    "get": {
                        "responses": {
                            "200": {"description": "ok", "schema": {"$ref": "#/definitions/Node"}}
                        }
                    }
                }
            },
        }
        self.assertTrue(is_openapi_document(s1))
        self.assertNotEqual(fingerprint_spec(s1), fingerprint_spec(s2))
        resolved = resolve_ref({"$ref": "#/definitions/Node"}, s1)
        self.assertIn("properties", resolved)

        findings = diff_openapi_documents(
            s1,
            s2,
            target_name="LegacySwagger",
            source_url="https://api.example.com/swagger.json",
            detected_at="2026-12-06T07:00:00Z",
        )
        codes = {f.change_code for f in findings}
        self.assertIn("RESPONSE_FIELD_REMOVED", codes)


if __name__ == "__main__":
    unittest.main()
