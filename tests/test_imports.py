HEADER = "external_id,client_ref,type,amount,currency,effective_date\n"
GOOD_1 = "a1,C-001,deposit,100.00,USD,2025-01-10\n"
GOOD_2 = "a2,C-001,fee,1.50,USD,2025-01-11\n"
BAD = (
    "b1,C-001,deposit,-5,USD,2025-01-10\n"
    "b2,C-001,deposit,5,ZZZ,2025-01-10\n"
    "b3,C-001,deposit,5,USD,2999-01-01\n"
    "b4,C-001,deposit,,USD,2025-01-10\n"
    "b5,C-001,deposit\n"
    "b6,C-001,deposit,5,USD,2025-01-10,extra\n"
)


def send(api, headers, text):
    return api.post("/imports", content=text.encode(), headers=headers | {"Content-Type": "text/csv"})


def test_bad_rows_do_not_block_good_rows(api, firm):
    result = send(api, firm["writer"], HEADER + GOOD_1 + BAD + GOOD_2).json()
    assert (result["created"], result["rejected"]) == (2, 6)
    assert [r["line"] for r in result["rows"] if r["status"] == "rejected"] == [3, 4, 5, 6, 7, 8]


def test_resending_a_file_adds_nothing(api, firm):
    send(api, firm["writer"], HEADER + GOOD_1 + GOOD_2)
    again = send(api, firm["writer"], HEADER + GOOD_1 + GOOD_2).json()
    assert (again["created"], again["duplicate"]) == (0, 2)


def test_repeated_row_inside_one_file_is_saved_once(api, firm):
    result = send(api, firm["writer"], HEADER + GOOD_1 + GOOD_1).json()
    assert (result["created"], result["duplicate"]) == (1, 1)


def test_unreadable_file_is_refused_whole(api, firm):
    assert send(api, firm["writer"], "who,what\n1,2\n").status_code == 400
    assert send(api, firm["writer"], HEADER + GOOD_1 + '"unclosed').status_code == 400
    assert send(api, firm["writer"], HEADER + GOOD_1).json()["created"] == 1


def test_reader_cannot_import(api, firm):
    assert send(api, firm["reader"], HEADER + GOOD_1).status_code == 403
