/* Close open competition dropdowns on paper cards when clicking outside or pressing Escape. */
(function () {
    document.addEventListener('click', function (event) {
        document.querySelectorAll('.paper-benchmarks-dropdown[open]').forEach(function (dropdown) {
            if (!dropdown.contains(event.target)) {
                dropdown.removeAttribute('open')
            }
        })
    })

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            document.querySelectorAll('.paper-benchmarks-dropdown[open]').forEach(function (dropdown) {
                dropdown.removeAttribute('open')
            })
        }
    })
})()
