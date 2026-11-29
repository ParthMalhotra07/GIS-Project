"""Regression checks for inclusive AOI pixel-center counting."""

from gee.lulc.export_maps import _aoi_center_mask


class FakeImage:
    def __init__(self, calls):
        self.calls = calls

    def reproject(self, projection):
        self.calls.append(("reproject", projection))
        return self

    def select(self, band):
        self.calls.append(("select", band))
        return self

    def gte(self, value):
        self.calls.append(("gte", value))
        return self

    def lte(self, value):
        self.calls.append(("lte", value))
        return self

    def And(self, other):
        return self

    def rename(self, name):
        self.calls.append(("rename", name))
        return self


class FakeEE:
    def __init__(self):
        self.calls = []

    class ImageFactory:
        def __init__(self, owner):
            self.owner = owner

        def pixelLonLat(self):
            return FakeImage(self.owner.calls)

    @property
    def Image(self):
        return self.ImageFactory(self)


def test_center_mask_includes_all_four_aoi_boundaries():
    ee = FakeEE()
    aoi = {"features": [{"geometry": {"type": "Polygon", "coordinates": [[
        [77.55, 12.65], [77.85, 12.65], [77.85, 12.95],
        [77.55, 12.95], [77.55, 12.65],
    ]]}}]}

    result = _aoi_center_mask(ee, aoi, "grid-projection")

    assert result.calls[-1] == ("rename", "inside_aoi")
    assert [item for item in ee.calls if item[0] in ("gte", "lte")] == [
        ("gte", 77.55), ("lte", 77.85),
        ("gte", 12.65), ("lte", 12.95),
    ]


def test_center_mask_rejects_nonrectangular_aoi():
    ee = FakeEE()
    aoi = {"features": [{"geometry": {"type": "Polygon", "coordinates": [[
        [77.55, 12.65], [77.85, 12.65], [77.70, 12.95], [77.55, 12.65],
    ]]}}]}
    import pytest
    with pytest.raises(ValueError, match="rectangular AOI"):
        _aoi_center_mask(ee, aoi, "grid-projection")
