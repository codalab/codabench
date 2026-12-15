<management>
    <!--Todo: ultimately decide whether this belongs on tasks:management or dataset:management
            Is currently at both locations-->
    <div class="ui top attached tabular menu" ref="tabs_menu">
        <div class="active item" data-tab="submissions">Submissions</div>
        <div class="item" data-tab="datasets">Datasets and programs</div>
        <div class="item" data-tab="tasks">Tasks</div>
        <div class="item" data-tab="bundles">Competition Bundles/Dumps</div>
        <div class="right menu">
            <div class="item">
                <help_button href="https://docs.codabench.org/latest/Organizers/Running_a_benchmark/Resource-Management/"
                             tooltip_position="left center">
                </help_button>
            </div>
        </div>
    </div>
    <div class="ui active bottom attached tab segment" data-tab="submissions">
        <submission-management></submission-management>
    </div>
    <div class="ui bottom attached tab segment" data-tab="datasets">
        <data-management></data-management>
    </div>
    <div class="ui bottom attached tab segment" data-tab="tasks">
        <task-management></task-management>
    </div>
    <div class="ui bottom attached tab segment" data-tab="bundles">
        <bundle-management></bundle-management>
    </div>

    <script>
        let self = this

        self.on('mount', () => {
            $('.ui.menu .item', self.root).tab()

            // Open a tab from the URL, e.g. /tasks/?tab=tasks
            // Why task and competition: they are read by <task-management>, so the Tasks tab must be shown
            let params = new URLSearchParams(window.location.search)
            let tab = params.get('tab') || ((params.has('task') || params.has('competition')) ? 'tasks' : null)
            if (tab) {
                $(self.refs.tabs_menu).children('.item').tab('change tab', tab)
            }
        })
    </script>

</management>
