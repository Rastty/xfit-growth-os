"use strict";
const assert = require("node:assert/strict");
const {firstDifference} = require("../scripts/xfit_rendered_text.cjs");

// Changes WordPress makes on its own are accepted.
assert.equal(firstDifference("Kaše 2×40 g\n – „Extra“ …", 'Kaše 2x40 g - "Extra" ...'), null);
// A changed price, amount or word is not.
assert.match(firstDifference("Celkem 129 Kč", "Celkem 119 Kč"), /live .*129.*expected .*119/);
assert.ok(firstDifference("30 příprav", "5 příprav"));
assert.ok(firstDifference("Ovesná kaše", "Rýžová kaše"));
assert.ok(firstDifference("Text", "Text navíc"));
console.log("RENDERED_TEXT_OK");
