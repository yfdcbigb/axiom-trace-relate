CREATE RANGE INDEX `theorem_choice` FOR (n:`Theorem`) ON (n.`usesChoice`);
CREATE FULLTEXT INDEX `theorem_text` FOR (n:`Theorem`) ON EACH [n.`text`, n.`label`] OPTIONS {indexConfig: {`fulltext.analyzer`: 'english',`fulltext.eventually_consistent`: false}};
CREATE VECTOR INDEX `theorem_vec` FOR (n:`Theorem`) ON (n.`embedding`) WITH [n.`usesChoice`, n.`mathbox`] OPTIONS {indexConfig: {`vector.default_search_expansion_factor`: 3.0,`vector.dimensions`: 384,`vector.hnsw.ef_construction`: 100,`vector.hnsw.m`: 16,`vector.quantization.type`: 'BINARY',`vector.similarity_function`: 'COSINE'}};
CREATE CONSTRAINT `assertion_label` FOR (n:`Assertion`) REQUIRE (n.`label`) IS UNIQUE;
CREATE CONSTRAINT `section_sid` FOR (n:`Section`) REQUIRE (n.`sid`) IS UNIQUE;
