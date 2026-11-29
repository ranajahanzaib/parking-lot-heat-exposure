from pipelines.process_vegetation import reflectance_metadata


def test_sentinel_metadata_maps_band_offsets_to_physical_band_names():
    xml = """<Level-2A_User_Product>
      <BOA_QUANTIFICATION_VALUE>10000</BOA_QUANTIFICATION_VALUE>
      <Spectral_Information bandId="3" physicalBand="B2" />
      <Spectral_Information bandId="4" physicalBand="B3" />
      <Spectral_Information bandId="5" physicalBand="B4" />
      <Spectral_Information bandId="8" physicalBand="B8" />
      <BOA_ADD_OFFSET_VALUES_LIST>
        <BOA_ADD_OFFSET band_id="3">-1000</BOA_ADD_OFFSET>
        <BOA_ADD_OFFSET band_id="4">-1000</BOA_ADD_OFFSET>
        <BOA_ADD_OFFSET band_id="5">-1000</BOA_ADD_OFFSET>
        <BOA_ADD_OFFSET band_id="8">-1000</BOA_ADD_OFFSET>
      </BOA_ADD_OFFSET_VALUES_LIST>
    </Level-2A_User_Product>"""

    quantification, offsets = reflectance_metadata(xml)

    assert quantification == 10000
    assert offsets == {"B02": -1000, "B03": -1000, "B04": -1000, "B08": -1000}
