from app.indexing.terms import lucene_query, search_terms


def test_identifiers_are_split_into_words() -> None:
    assert (
        search_terms("SubmitPurchaseRequest(ctx)")
        == "submit purchase request submitpurchaserequest ctx"
    )
    assert (
        search_terms("purchase_requests HTTPServer") == "purchase requests http server httpserver"
    )


def test_query_escapes_lucene_syntax() -> None:
    query = lucene_query('approve "purchase" request && (drop) OR *')

    assert query == "approve purchase request drop or"
    assert lucene_query("a:b") == "a b"
