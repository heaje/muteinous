use std::panic::{catch_unwind, AssertUnwindSafe};

use pyo3::exceptions::{PyMemoryError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

pyo3::create_exception!(muteinous_oozextract, OodleError, PyValueError);

#[pyfunction]
fn decompress<'py>(
    py: Python<'py>,
    data: &Bound<'py, PyBytes>,
    output_size: &Bound<'py, pyo3::types::PyAny>,
) -> PyResult<Bound<'py, PyBytes>> {
    let output_size = output_size
        .extract::<usize>()
        .map_err(|error| OodleError::new_err(error.to_string()))?;
    if output_size > isize::MAX as usize {
        return Err(PyMemoryError::new_err(
            "output size exceeds the maximum supported allocation",
        ));
    }
    let input = data.as_bytes();
    PyBytes::new_with(py, output_size, |output| {
        let result = py.detach(|| {
            catch_unwind(AssertUnwindSafe(|| {
                oozextract::Extractor::new().read_from_slice(input, output)
            }))
        });

        match result {
            Ok(Ok(written)) if written == output_size => Ok(()),
            Ok(Ok(written)) => Err(OodleError::new_err(format!(
                "Oodle decoder returned {written} bytes; expected {output_size}"
            ))),
            Ok(Err(error)) => Err(OodleError::new_err(error.to_string())),
            Err(_) => Err(OodleError::new_err("Oodle decoder panicked")),
        }
    })
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("OodleError", m.py().get_type::<OodleError>())?;
    m.add_function(wrap_pyfunction!(decompress, m)?)?;
    Ok(())
}
