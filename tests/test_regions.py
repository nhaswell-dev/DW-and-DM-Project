from etl.regions import CENSUS_REGION, census_region


def test_census_region():
    assert len(CENSUS_REGION) == 51
    assert census_region("ga") == "South" and census_region("DC") == "South"
    assert census_region("NY") == "Northeast" and census_region("OH") == "Midwest" and census_region("CA") == "West"
    assert census_region("PR") is None and census_region(None) is None
