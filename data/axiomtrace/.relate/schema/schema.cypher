CREATE RANGE INDEX `theorem_choice` FOR (n:`Theorem`) ON (n.`usesChoice`);
CREATE CONSTRAINT `assertion_label` FOR (n:`Assertion`) REQUIRE (n.`label`) IS UNIQUE;
CREATE CONSTRAINT `section_sid` FOR (n:`Section`) REQUIRE (n.`sid`) IS UNIQUE;
