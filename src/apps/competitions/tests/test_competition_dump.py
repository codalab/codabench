import os
import zipfile
from datetime import timedelta
from tempfile import TemporaryDirectory

import oyaml as yaml
from django.core.files.base import ContentFile
from django.test import TestCase
from django.utils.timezone import now

from competitions.models import CompetitionDump, Page
from competitions.tasks import create_competition_dump
from competitions.unpackers.v2 import V2Unpacker
from factories import (
    ColumnFactory, CompetitionFactory, DataFactory, LeaderboardFactory, PhaseFactory, SolutionFactory, TagFactory,
    TaskFactory, UserFactory,
)


class CompetitionDumpTests(TestCase):
    def make_data(self, data_type):
        data = DataFactory(created_by=self.user, type=data_type)
        data.data_file.save(f"{data_type}.zip", ContentFile(data_type.encode()))
        return data

    def setUp(self):
        self.user = UserFactory()
        self.comp = CompetitionFactory(
            created_by=self.user, terms="Terms", report="https://example.org/report", enable_human_in_the_loop=True,
        )
        self.tag = TagFactory()
        self.comp.tags.add(self.tag)
        Page.objects.create(competition=self.comp, title="Overview", content="Overview content", index=0)

        # A single task, with a solution, shared by both phases
        solution = SolutionFactory(data=self.make_data("solution"))
        self.task = TaskFactory(
            created_by=self.user,
            scoring_program=self.make_data("scoring_program"),
            reference_data=self.make_data("reference_data"),
            ingestion_only_during_scoring=True,
            solutions=[solution],
        )

        # Each phase has its own leaderboard
        leaderboard_1 = LeaderboardFactory(primary_index=1)
        ColumnFactory(leaderboard=leaderboard_1, index=0)
        ColumnFactory(leaderboard=leaderboard_1, index=1)
        leaderboard_2 = LeaderboardFactory()
        ColumnFactory(leaderboard=leaderboard_2, index=0)

        # The same starting kit is used by both phases
        starting_kit = self.make_data("starting_kit")
        PhaseFactory(
            competition=self.comp, index=0, start=now() - timedelta(days=10), end=now() - timedelta(days=5),
            tasks=[self.task], leaderboard=leaderboard_1, starting_kit=starting_kit,
            public_data=self.make_data("public_data"),
        )
        PhaseFactory(
            competition=self.comp, index=1, start=now() - timedelta(days=4),
            tasks=[self.task], leaderboard=leaderboard_2, starting_kit=starting_kit,
        )

    def test_dump_with_files_can_be_unpacked_without_losing_anything(self):
        create_competition_dump(self.comp.pk)
        dump = CompetitionDump.objects.get(competition=self.comp)

        with TemporaryDirectory() as temp_dir:
            with zipfile.ZipFile(dump.dataset.data_file.open("rb")) as zip_file:
                file_names = zip_file.namelist()
                zip_file.extractall(temp_dir)
            with open(os.path.join(temp_dir, "competition.yaml")) as f:
                competition_yaml = yaml.safe_load(f)

            # Shared task, solution and starting kit are written once
            assert len(file_names) == len(set(file_names))
            assert len(competition_yaml["tasks"]) == 1
            assert len(competition_yaml["solutions"]) == 1
            assert [phase["tasks"] for phase in competition_yaml["phases"]] == [[0], [0]]

            unpacker = V2Unpacker(competition_yaml=competition_yaml, temp_directory=temp_dir, creator=self.user)
            unpacker.unpack()
            new_comp = unpacker.save()

        assert new_comp.pk != self.comp.pk
        assert new_comp.report == "https://example.org/report"
        assert new_comp.enable_human_in_the_loop
        assert list(new_comp.tags.all()) == [self.tag]
        assert new_comp.terms == "Terms"

        phase_1, phase_2 = new_comp.phases.order_by("index")
        new_task = phase_1.tasks.get()
        assert list(phase_2.tasks.all()) == [new_task]
        assert new_task.pk != self.task.pk
        assert new_task.ingestion_only_during_scoring
        assert new_task.solutions.count() == 1

        assert phase_1.starting_kit is not None
        assert phase_1.starting_kit == phase_2.starting_kit
        assert phase_1.public_data is not None
        assert phase_2.public_data is None

        assert phase_1.leaderboard != phase_2.leaderboard
        assert phase_1.leaderboard.primary_index == 1
        assert phase_1.leaderboard.columns.count() == 2
        assert phase_2.leaderboard.columns.count() == 1
