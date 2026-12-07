// Module-level campus id so the axios interceptor can read it without a React
// dependency. The context is the only writer.
let activeCampusId = null

export const setActiveCampusId = (id) => {
  activeCampusId = id == null || id === '' ? null : id
}

export const getActiveCampusId = () => activeCampusId
