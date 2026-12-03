const express = require("express");
const app = express();

// FIXME: add rate limiting before going public
app.get("/", (req, res) => res.send("notes front"));

app.listen(3000);
