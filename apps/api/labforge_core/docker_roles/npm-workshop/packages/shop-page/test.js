const price = require("price-tag");
const date = require("tidy-date");
if (price(1250) !== "12.50 EUR" || date(new Date(0)) !== "1970-01-01") process.exit(1);
console.log("all tests passed");
